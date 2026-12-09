import json
import sys
from collections import Counter

REQUIRED = {'simple': 15, 'complex': 10, 'cross_doc': 10, 'exclusion': 5, 'unanswerable': 5, 'irrelevant': 5}
FILES = ['eval/questions_shahzad.jsonl', 'eval/questions_amir.jsonl']

rows, problems = [], []
for path in FILES:
    for n, line in enumerate(open(path, encoding='utf-8'), start=1):
        if not line.strip():
            continue
        where = '%s line %d' % (path, n)
        try:
            r = json.loads(line)
        except ValueError as e:
            problems.append(where + ': not valid JSON (' + str(e) + ')')
            continue
        cat = r.get('category')
        if cat not in REQUIRED:
            problems.append(where + ': unknown category ' + str(cat))
        if not r.get('question'):
            problems.append(where + ': empty question')
        if r.get('answerable') is True:
            if not r.get('reference_answer') or r.get('reference_answer') == 'ABSTAIN' or '...' in r['reference_answer']:
                problems.append(where + ': answerable question needs a real reference_answer')
            sources = r.get('reference_sources') or []
            if not sources:
                problems.append(where + ': answerable question needs reference_sources')
            if cat == 'cross_doc' and len({s.get('file_name') for s in sources}) < 2:
                problems.append(where + ': cross_doc needs sources from 2 different files')
        elif r.get('answerable') is False:
            if r.get('reference_answer') != 'ABSTAIN' or r.get('reference_sources'):
                problems.append(where + ': unanswerable must have ABSTAIN and empty sources')
            if cat not in ('unanswerable', 'irrelevant'):
                problems.append(where + ': answerable=false only fits unanswerable or irrelevant')
        else:
            problems.append(where + ': answerable must be true or false')
        rows.append(r)

counts = Counter(r.get('category') for r in rows)
for cat, need in REQUIRED.items():
    if counts[cat] != need:
        problems.append('category %s has %d questions, needs %d' % (cat, counts[cat], need))
questions = [r.get('question') for r in rows]
if len(set(questions)) != len(questions):
    problems.append('there are duplicate questions')

if problems:
    print('PROBLEMS (nothing written):')
    for p in problems:
        print(' -', p)
    sys.exit(1)

with open('eval/dataset.jsonl', 'w', encoding='utf-8') as f:
    for i, r in enumerate(rows, start=1):
        out = {'id': 'q%02d' % i, **r}
        f.write(json.dumps(out, ensure_ascii=False) + '\n')
print('OK: wrote eval/dataset.jsonl with', len(rows), 'questions', dict(counts))
