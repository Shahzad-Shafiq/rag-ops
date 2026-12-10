"""Run the evaluation questions against one configuration and save the results.

Examples (run from the repo root, the stack must be up):
  python eval/collect.py A_baseline insurance_c512_o10 5
  python eval/collect.py R_k10 insurance_c512_o10 10 --retrieval-only
  python eval/collect.py C_k10 insurance_c512_o10 10 --limit 12
--limit N keeps a fixed subset of N answerable questions plus all 10 unanswerable/irrelevant ones.
"""
import argparse
import json
import re
import statistics
import time

import httpx

from evalutil import load_jsonl, page_metrics, stratified_ids

URL = 'http://localhost:8080/query'

p = argparse.ArgumentParser()
p.add_argument('name', help='a short name for this run, e.g. A_baseline')
p.add_argument('collection', help='Qdrant collection, e.g. insurance_c512_o10')
p.add_argument('top_k', type=int)
p.add_argument('--retrieval-only', action='store_true', help='skip the LLM (no Groq tokens used)')
p.add_argument('--limit', type=int, default=0,
               help='fixed subset of N answerable questions + all unanswerable/irrelevant ones')
p.add_argument('--sleep', type=float, default=2.0, help='pause between LLM questions (rate limit)')
a = p.parse_args()

dataset = load_jsonl('eval/dataset.jsonl')
if a.limit:
    keep = set(stratified_ids(dataset, a.limit))
    dataset = [r for r in dataset if r['id'] in keep or not r['answerable']]
generate = not a.retrieval_only
print('run %s: %d questions, collection=%s, top_k=%d, generate=%s'
      % (a.name, len(dataset), a.collection, a.top_k, generate))


def ask(question):
    err = None
    for attempt in range(4):
        try:
            r = httpx.post(URL, timeout=180, json={'question': question, 'top_k': a.top_k,
                                                   'collection': a.collection, 'generate': generate})
            if r.status_code == 200:
                return r.json(), None
            err = 'HTTP %d' % r.status_code
        except httpx.HTTPError as e:
            err = type(e).__name__
        wait = 30 * (attempt + 1)
        print('   failed (%s), retrying in %ds' % (err, wait))
        time.sleep(wait)
    return None, err


out = []
for i, row in enumerate(dataset, start=1):
    t = time.perf_counter()
    r, err = ask(row['question'])
    row = dict(row)
    if r is None:
        row.update(response='', contexts=[], abstained=None, retrieved=[], latency_ms={}, error=err)
    else:
        row.update(response=r['answer'], contexts=r['contexts'], abstained=r['abstained'],
                   retrieved=r['retrieved'], latency_ms=r['latency_ms'], error=None)
    row['latency_s'] = round(time.perf_counter() - t, 3)
    out.append(row)
    print('%2d/%d %-12s abstained=%-5s %6.0f ms  %s' % (i, len(dataset), row['category'], row['abstained'],
          row['latency_s'] * 1000, row['question'][:60]))
    if generate:
        time.sleep(a.sleep)

with open('eval/results/%s.jsonl' % a.name, 'w', encoding='utf-8') as f:
    for row in out:
        f.write(json.dumps(row, ensure_ascii=False) + '\n')

m = re.search(r'_c(\d+)_o(\d+)', a.collection)
meta = {'name': a.name, 'collection': a.collection, 'top_k': a.top_k, 'generate': generate,
        'limit': a.limit, 'chunk_size': int(m.group(1)) if m else None,
        'overlap_pct': int(m.group(2)) if m else None}
with open('eval/results/%s.meta.json' % a.name, 'w', encoding='utf-8') as f:
    json.dump(meta, f, indent=2)

ok = [x for x in out if not x['error']]
errors = len(out) - len(ok)
neg = [x for x in ok if not x['answerable']]
pos = [x for x in ok if x['answerable']]
pm = [m for m in (page_metrics(x) for x in pos) if m]
lat = [x['latency_s'] for x in ok]
print('\n=== %s ===' % a.name)
print('errors:', errors, '/', len(out))
if neg:
    print('correct abstention on unanswerable/irrelevant: %d / %d' % (sum(bool(x['abstained']) for x in neg), len(neg)))
if pos:
    print('wrong abstention on answerable: %d / %d' % (sum(bool(x['abstained']) for x in pos), len(pos)))
if pm:
    print('page-level context precision: %.3f   recall: %.3f   hit rate: %.3f'
          % (statistics.mean(m['precision'] for m in pm), statistics.mean(m['recall'] for m in pm),
             statistics.mean(m['hit'] for m in pm)))
if lat:
    print('latency avg: %.2f s   p95: %.2f s' % (statistics.mean(lat), sorted(lat)[int(0.95 * (len(lat) - 1))]))
print('saved eval/results/%s.jsonl' % a.name)
