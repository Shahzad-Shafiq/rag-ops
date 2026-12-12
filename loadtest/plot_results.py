"""Turn the Locust CSV files and docker stats files into one table and four charts.

  python loadtest/plot_results.py
Reads loadtest/results/r{replicas}_u{users}_stats.csv and stats_r{replicas}_u{users}.csv
"""
import glob
import os
import re

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

RES = os.environ.get('RES', 'loadtest/results')  # RES=loadtest/results/real for the real-LLM runs
PROJECT = os.environ.get('COMPOSE_PROJECT', 'rag-ops')


def read_text(path):
    for enc in ('utf-8-sig', 'utf-16'):
        try:
            with open(path, encoding=enc) as f:
                return f.read()
        except UnicodeError:
            continue
    return ''


def to_mib(text):
    m = re.match(r'([\d.]+)\s*([KMG]i?B|B)', text.strip())
    if not m:
        return 0.0
    v, unit = float(m.group(1)), m.group(2)
    return v * {'B': 1 / 2**20, 'KiB': 1 / 1024, 'KB': 1 / 1024, 'MiB': 1, 'MB': 1, 'GiB': 1024, 'GB': 1024}[unit]


def docker_stats(path):
    """Sum CPU % and memory per compose service from one 'docker stats' snapshot."""
    per_service = {}
    for line in read_text(path).splitlines():
        parts = line.strip().split(',')
        if len(parts) < 3 or '%' not in parts[1]:
            continue
        name = parts[0]
        if name.startswith(PROJECT + '-'):
            name = name[len(PROJECT) + 1:]
        service = re.sub(r'-\d+$', '', name)
        cpu = float(parts[1].replace('%', '') or 0)
        mem = to_mib(parts[2].split('/')[0])
        s = per_service.setdefault(service, {'cpu': 0.0, 'mem': 0.0})
        s['cpu'] += cpu
        s['mem'] += mem
    return per_service


rows = []
for path in glob.glob(os.path.join(RES, 'r*_u*_stats.csv')):
    m = re.search(r'r(\d+)_u(\d+)_stats\.csv$', path)
    if not m:
        continue
    replicas, users = int(m.group(1)), int(m.group(2))
    df = pd.read_csv(path)
    agg = df[df['Name'] == 'Aggregated'].iloc[0]
    count = float(agg['Request Count'])
    fails = float(agg['Failure Count'])
    row = {'replicas': replicas, 'users': users, 'requests': int(count),
           'throughput_rps': round(float(agg['Requests/s']), 2),
           'avg_ms': round(float(agg['Average Response Time']), 0),
           'p95_ms': round(float(agg['95%']), 0),
           'error_pct': round(100 * fails / count, 2) if count else 0.0}
    stats_path = os.path.join(RES, 'stats_r%d_u%d.csv' % (replicas, users))
    if os.path.exists(stats_path):
        st = docker_stats(stats_path)
        app = ['gateway', 'retrieval', 'embedding', 'generation']
        row['cpu_total_pct'] = round(sum(v['cpu'] for v in st.values()), 1)
        row['mem_total_mib'] = round(sum(v['mem'] for v in st.values()), 0)
        for svc in app:
            row['cpu_%s' % svc] = round(st.get(svc, {}).get('cpu', 0.0), 1)
        busiest = max(st.items(), key=lambda kv: kv[1]['cpu'])[0] if st else ''
        row['busiest_service'] = busiest
    rows.append(row)

if not rows:
    raise SystemExit('No Locust results found in %s' % RES)

table = pd.DataFrame(rows).sort_values(['replicas', 'users'])
table.to_csv(os.path.join(RES, 'summary.csv'), index=False)
with open(os.path.join(RES, 'summary.md'), 'w', encoding='utf-8') as f:
    cols = list(table.columns)
    f.write('| ' + ' | '.join(cols) + ' |\n|' + '---|' * len(cols) + '\n')
    for _, r in table.iterrows():
        f.write('| ' + ' | '.join(str(r[c]) for c in cols) + ' |\n')
print(table.to_string(index=False))


def chart(column, ylabel, filename, title):
    fig, ax = plt.subplots(figsize=(8, 5))
    for rep, grp in table.groupby('replicas'):
        ax.plot(grp['users'], grp[column], marker='o', label='%d replica(s)' % rep)
    ax.set_xlabel('concurrent users')
    ax.set_ylabel(ylabel)
    ax.set_title(title)
    ax.grid(alpha=0.3)
    ax.legend()
    fig.tight_layout()
    fig.savefig(os.path.join(RES, filename), dpi=150)
    plt.close(fig)


chart('throughput_rps', 'requests per second', 'chart_throughput.png', 'Throughput vs users')
chart('p95_ms', 'P95 latency (ms)', 'chart_p95_latency.png', 'P95 latency vs users')
chart('avg_ms', 'average latency (ms)', 'chart_avg_latency.png', 'Average latency vs users')
chart('error_pct', 'error rate (%)', 'chart_errors.png', 'Error rate vs users')
if 'cpu_total_pct' in table.columns:
    chart('cpu_total_pct', 'CPU of all containers (% of one core)', 'chart_cpu.png', 'CPU vs users')
print('\nwrote loadtest/results/summary.md, summary.csv and chart_*.png')
