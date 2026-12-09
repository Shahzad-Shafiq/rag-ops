"""Print the chunks retrieval returns for a question (debugging helper).

Usage:  python scripts/show_retrieved.py "Does motor insurance cover damage caused by flooding?" [top_k]
"""
import sys

import httpx

question = sys.argv[1]
top_k = int(sys.argv[2]) if len(sys.argv) > 2 else 5
r = httpx.post('http://localhost:8080/query', json={'question': question, 'top_k': top_k}, timeout=120)
r.raise_for_status()
d = r.json()
print('abstained:', d['abstained'])
for i, (meta, text) in enumerate(zip(d['retrieved'], d['contexts']), start=1):
    print('\n[%d] score=%s  %s  page %s' % (i, meta['score'], meta['file_name'], meta['page']))
    print('    ' + text[:300].replace('\n', ' '))
print('\nANSWER:', d['answer'][:400].replace('\n', ' '))
