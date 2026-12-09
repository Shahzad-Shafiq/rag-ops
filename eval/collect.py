import json
import sys
import time

import httpx

config, collection, top_k = sys.argv[1], sys.argv[2], int(sys.argv[3])
rows = [json.loads(line) for line in open('eval/dataset.jsonl', encoding='utf-8') if line.strip()]
out_rows = []
for row in rows:
    t = time.perf_counter()
    resp = httpx.post('http://localhost:8080/query', timeout=120,
                      json={'question': row['question'], 'top_k': top_k, 'collection': collection})
    if resp.status_code != 200:
        print('FAILED', row['id'], resp.status_code)
        row.update(response='', contexts=[], abstained=False, retrieved=[], error=resp.status_code)
    else:
        r = resp.json()
        row.update(response=r['answer'], contexts=r['contexts'], abstained=r['abstained'],
                   retrieved=r['retrieved'])
    row['latency_s'] = round(time.perf_counter() - t, 3)
    out_rows.append(row)
    time.sleep(25)  # stay under the Groq free-tier 8K tokens/min limit

with open('eval/results/%s.jsonl' % config, 'w', encoding='utf-8') as f:
    for row in out_rows:
        f.write(json.dumps(row, ensure_ascii=False) + '\n')

neg = [x for x in out_rows if not x['answerable']]
pos = [x for x in out_rows if x['answerable']]
print('correct abstention on unanswerable/irrelevant:', sum(x['abstained'] for x in neg), '/', len(neg))
print('wrong abstention on answerable:', sum(x['abstained'] for x in pos), '/', len(pos))
