"""Combine every run in eval/results into one table and two charts.

  python eval/summarize.py
"""
import glob
import json
import os
import statistics

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt  # noqa: E402

from evalutil import load_jsonl, page_metrics  # noqa: E402


def mean(xs):
    xs = [x for x in xs if x is not None]
    return round(statistics.mean(xs), 3) if xs else None


def server_s(r):
    total = (r.get('latency_ms') or {}).get('total')
    return total / 1000 if total is not None else r.get('latency_s')


def p95(xs):
    xs = sorted(x for x in xs if x is not None)
    return round(xs[int(0.95 * (len(xs) - 1))], 3) if xs else None


table = []
for meta_path in sorted(glob.glob('eval/results/*.meta.json')):
    meta = json.load(open(meta_path, encoding='utf-8'))
    if meta['name'].startswith('F_'):  # failure-test runs are not experiment configurations
        continue
    rows = load_jsonl('eval/results/%s.jsonl' % meta['name'])
    ok = [r for r in rows if not r.get('error')]
    pos = [r for r in ok if r['answerable']]
    neg = [r for r in ok if not r['answerable']]
    pm = [m for m in (page_metrics(r) for r in pos) if m]
    line = {
        'config': meta['name'], 'chunk': meta['chunk_size'], 'overlap_%': meta['overlap_pct'],
        'top_k': meta['top_k'], 'mode': 'end-to-end' if meta['generate'] else 'retrieval-only',
        'questions': len(rows), 'errors': len(rows) - len(ok),
        'ctx_precision': mean(m['avg_precision'] for m in pm),
        'ctx_recall': mean(m['recall'] for m in pm),
        'hit_rate': mean(m['hit'] for m in pm),
        'abstain_ok': '%d/%d' % (sum(bool(r['abstained']) for r in neg), len(neg)) if neg else '',
        'false_abstain': '%d/%d' % (sum(bool(r['abstained']) for r in pos), len(pos)) if pos else '',
        'retrieval_ms': mean((r.get('latency_ms') or {}).get('embed_retrieve') for r in ok),
        # server-side end-to-end time of the successful request (excludes the client's 30 s waits
        # after a rate-limited attempt, which collect.py's wall-clock latency_s includes)
        'avg_latency_s': mean(server_s(r) for r in ok) if meta['generate'] else None,
        'p95_latency_s': p95(server_s(r) for r in ok) if meta['generate'] else None,
        'client_retries': sum(1 for r in ok if r['latency_s'] > 25) if meta['generate'] else None,
    }
    ragas_path = 'eval/results/%s_ragas.json' % meta['name']
    if os.path.exists(ragas_path):
        rg = json.load(open(ragas_path, encoding='utf-8'))
        line['ragas_n'] = rg.get('n')
        line['faithfulness'] = rg.get('faithfulness')
        line['answer_relevancy'] = rg.get('answer_relevancy')
        line['answer_correctness'] = rg.get('answer_correctness')
        line['llm_ctx_precision'] = rg.get('llm_context_precision_with_reference')
        line['llm_ctx_recall'] = rg.get('context_recall')
        # the same Ragas scores over the questions the system actually answered (false abstentions
        # score ~0 on every metric, so the two views separate answer quality from refusals)
        csv_path = 'eval/results/%s_ragas.csv' % meta['name']
        if os.path.exists(csv_path):
            import pandas as pd
            d = pd.read_csv(csv_path)
            refused = {r['id'] for r in rows if r.get('abstained')}
            d = d[~d['id'].isin(refused)]
            line['answered_n'] = len(d)
            for col, short in [('faithfulness', 'faith_answered'), ('answer_relevancy', 'relev_answered'),
                               ('answer_correctness', 'correct_answered')]:
                if col in d:
                    line[short] = round(float(d[col].mean()), 3) if d[col].notna().any() else None
    table.append(line)

if not table:
    raise SystemExit('No runs found in eval/results. Run eval/collect.py first.')

cols = ['config', 'chunk', 'overlap_%', 'top_k', 'mode', 'questions', 'errors', 'ctx_precision', 'ctx_recall',
        'hit_rate', 'abstain_ok', 'false_abstain', 'retrieval_ms', 'avg_latency_s', 'p95_latency_s',
        'client_retries', 'ragas_n', 'faithfulness', 'answer_relevancy', 'answer_correctness', 'llm_ctx_precision',
        'llm_ctx_recall', 'answered_n', 'faith_answered', 'relev_answered', 'correct_answered']
cols = [c for c in cols if any(t.get(c) not in (None, '') for t in table)]


def cell(v):
    return '' if v is None else str(v)


md = ['| ' + ' | '.join(cols) + ' |', '|' + '---|' * len(cols)]
md += ['| ' + ' | '.join(cell(t.get(c)) for c in cols) + ' |' for t in table]
open('eval/results/summary.md', 'w', encoding='utf-8').write('\n'.join(md) + '\n')
with open('eval/results/summary.csv', 'w', encoding='utf-8') as f:
    f.write(','.join(cols) + '\n')
    for t in table:
        f.write(','.join(cell(t.get(c)) for c in cols) + '\n')
print('\n'.join(md))

# Chart 1: retrieval quality per configuration
names = [t['config'] for t in table]
x = range(len(names))
fig, ax1 = plt.subplots(figsize=(11, 5))
ax1.bar([i - 0.2 for i in x], [t['ctx_precision'] or 0 for t in table], width=0.4, label='context precision')
ax1.bar([i + 0.2 for i in x], [t['ctx_recall'] or 0 for t in table], width=0.4, label='context recall')
ax1.set_xticks(list(x))
ax1.set_xticklabels(names, rotation=30, ha='right')
ax1.set_ylim(0, 1)
ax1.set_ylabel('score (page-level)')
ax2 = ax1.twinx()
ax2.plot(list(x), [t['retrieval_ms'] or 0 for t in table], 'ko--', label='retrieval latency (ms)')
ax2.set_ylabel('retrieval latency (ms)')
fig.legend(loc='upper left', bbox_to_anchor=(0.08, 0.92))
ax1.set_title('Retrieval quality and latency per configuration')
fig.tight_layout()
fig.savefig('eval/results/chart_retrieval.png', dpi=150)

# Chart 2: Ragas scores of the end-to-end configurations
rg = [t for t in table if t.get('faithfulness') is not None or t.get('answer_correctness') is not None]
if rg:
    metrics = ['faithfulness', 'answer_relevancy', 'answer_correctness', 'llm_ctx_precision', 'llm_ctx_recall']
    metrics = [m for m in metrics if any(t.get(m) is not None for t in rg)]
    fig, ax = plt.subplots(figsize=(11, 5))
    w = 0.8 / len(rg)
    for i, t in enumerate(rg):
        ax.bar([j + i * w for j in range(len(metrics))], [t.get(m) or 0 for m in metrics], width=w,
               label='%s (avg %.1f s)' % (t['config'], t['avg_latency_s'] or 0))
    ax.set_xticks([j + w * (len(rg) - 1) / 2 for j in range(len(metrics))])
    ax.set_xticklabels(metrics)
    ax.set_ylim(0, 1)
    ax.set_title('Ragas scores of the end-to-end configurations')
    ax.legend()
    fig.tight_layout()
    fig.savefig('eval/results/chart_ragas.png', dpi=150)
print('\nwrote eval/results/summary.md, summary.csv, chart_retrieval.png' + (', chart_ragas.png' if rg else ''))
