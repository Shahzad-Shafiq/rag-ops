"""Score one collected run with Ragas. Runs inside the 'ragas' container (see docker-compose.yml).

  docker compose --profile tools run --rm ragas python eval/run_ragas.py A_c512_o10_k5 --limit 8
  docker compose --profile tools run --rm ragas python eval/run_ragas.py B_c256_o10_k5 --limit 8 --key-var JUDGE_API_KEY_2
"""
import argparse
import json
import math
import os

import httpx
from langchain_core.embeddings import Embeddings
from langchain_openai import ChatOpenAI
from ragas import EvaluationDataset, RunConfig, evaluate
from ragas.embeddings import LangchainEmbeddingsWrapper
from ragas.llms import LangchainLLMWrapper
from ragas.metrics import (AnswerCorrectness, Faithfulness, LLMContextPrecisionWithReference,
                           LLMContextRecall, ResponseRelevancy)

from evalutil import load_jsonl, stratified_ids

EMBED_URL = os.environ.get('EMBED_URL', 'http://embedding:8000/embed')


class ServiceEmbeddings(Embeddings):
    """Uses our own embedding service, so Ragas needs no extra model or API."""

    def _embed(self, texts):
        r = httpx.post(EMBED_URL, json={'texts': texts, 'is_query': True}, timeout=120)
        r.raise_for_status()
        return r.json()['vectors']

    def embed_documents(self, texts):
        return self._embed(texts)

    def embed_query(self, text):
        return self._embed([text])[0]


p = argparse.ArgumentParser()
p.add_argument('name', help='the run name used with collect.py')
p.add_argument('--limit', type=int, default=0, help='score only the fixed subset of N answerable questions')
p.add_argument('--llm-context', action='store_true', help='also run the LLM context precision/recall metrics')
p.add_argument('--workers', type=int, default=2)
p.add_argument('--key-var', default='JUDGE_API_KEY',
               help='name of the .env variable that holds the judge key (JUDGE_API_KEY or JUDGE_API_KEY_2)')
a = p.parse_args()

rows = load_jsonl('eval/results/%s.jsonl' % a.name)
rows = [r for r in rows if r['answerable'] and not r.get('error') and r.get('response')]
if a.limit:
    keep = stratified_ids(load_jsonl('eval/dataset.jsonl'), a.limit)
    rows = [r for r in rows if r['id'] in keep]
if not rows:
    raise SystemExit('No answered questions found. Was %s collected WITHOUT --retrieval-only?' % a.name)

samples = [{'user_input': r['question'], 'retrieved_contexts': r['contexts'] or [''],
            'response': r['response'], 'reference': r['reference_answer']} for r in rows]
dataset = EvaluationDataset.from_list(samples)

judge_kwargs = {}
if os.environ.get('JUDGE_REASONING_EFFORT'):  # gpt-oss models: 'low' saves tokens on the free tier
    judge_kwargs['reasoning_effort'] = os.environ['JUDGE_REASONING_EFFORT']
judge = ChatOpenAI(model=os.environ['JUDGE_MODEL'], base_url=os.environ['JUDGE_BASE_URL'],
                   api_key=os.environ[a.key_var], temperature=0, timeout=120, max_retries=0, **judge_kwargs)
llm = LangchainLLMWrapper(judge)
emb = LangchainEmbeddingsWrapper(ServiceEmbeddings())
metrics = [Faithfulness(), ResponseRelevancy(strictness=1), AnswerCorrectness()]
if a.llm_context:
    metrics += [LLMContextPrecisionWithReference(), LLMContextRecall()]

print('Scoring %d questions of %s with judge %s (key from %s) ...'
      % (len(rows), a.name, os.environ['JUDGE_MODEL'], a.key_var))
result = evaluate(dataset, metrics=metrics, llm=llm, embeddings=emb,
                  run_config=RunConfig(max_workers=a.workers, timeout=300, max_retries=12, max_wait=90),
                  raise_exceptions=False, show_progress=True)

df = result.to_pandas()
df.insert(0, 'id', [r['id'] for r in rows])
df.insert(1, 'category', [r['category'] for r in rows])
df.to_csv('eval/results/%s_ragas.csv' % a.name, index=False)

score_cols = [c for c in df.columns if c not in ('id', 'category', 'user_input', 'retrieved_contexts',
                                                  'response', 'reference')]
summary = {'name': a.name, 'n': len(rows), 'judge': os.environ['JUDGE_MODEL']}
for c in score_cols:
    vals = [float(v) for v in df[c] if v is not None and not (isinstance(v, float) and math.isnan(v))]
    summary[c] = round(sum(vals) / len(vals), 4) if vals else None
    summary[c + '_failed'] = len(df) - len(vals)
with open('eval/results/%s_ragas.json' % a.name, 'w', encoding='utf-8') as f:
    json.dump(summary, f, indent=2)
print(json.dumps(summary, indent=2))
