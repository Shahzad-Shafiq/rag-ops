"""Shared helpers for the Day 2 evaluation scripts."""
import json

ANSWERABLE_ORDER = ['simple', 'complex', 'cross_doc', 'exclusion']


def load_jsonl(path):
    with open(path, encoding='utf-8') as f:
        return [json.loads(line) for line in f if line.strip()]


def stratified_ids(dataset_rows, n):
    """The same fixed subset every time: answerable questions, taken round-robin by category."""
    groups = {c: [r['id'] for r in dataset_rows if r.get('answerable') and r['category'] == c]
              for c in ANSWERABLE_ORDER}
    picked = []
    while len(picked) < n and any(groups.values()):
        for c in ANSWERABLE_ORDER:
            if groups[c] and len(picked) < n:
                picked.append(groups[c].pop(0))
    return picked


def page_ids(items):
    return ['%s#%s' % (x['file_name'], x['page']) for x in items]


def page_metrics(row):
    """Page-level context precision and recall (ID-based, like Ragas's ID-based metrics)."""
    retrieved = page_ids(row.get('retrieved') or [])
    reference = set(page_ids(row.get('reference_sources') or []))
    if not reference or not retrieved:
        return None
    relevant = [rid in reference for rid in retrieved]
    precision = sum(relevant) / len(retrieved)
    recall = len(reference & set(retrieved)) / len(reference)
    # rank-aware precision (average precision over relevant positions), like Ragas context precision
    hits, ap = 0, 0.0
    for k, rel in enumerate(relevant, start=1):
        if rel:
            hits += 1
            ap += hits / k
    avg_precision = ap / hits if hits else 0.0
    return {'precision': precision, 'recall': recall, 'avg_precision': avg_precision,
            'hit': 1.0 if hits else 0.0}
