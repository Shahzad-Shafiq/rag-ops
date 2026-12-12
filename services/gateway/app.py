import time

import httpx
from fastapi import HTTPException
from prometheus_client import Counter, Histogram
from pydantic import BaseModel

from common.logging_setup import get_logger, request_id_var
from common.service import create_app

app = create_app('gateway')
log = get_logger('gateway')
# No keep-alive: every call opens a new connection, so Docker DNS spreads calls over all
# retrieval/generation replicas instead of pinning them to the first few connections.
http = httpx.Client(timeout=httpx.Timeout(60, connect=3),
                    limits=httpx.Limits(max_keepalive_connections=0))

B = [0.1, 0.25, 0.5, 0.75, 1, 1.5, 2, 3, 4, 6, 8, 12, 20, 30]
QUERY_LAT = Histogram('rag_query_duration_seconds', 'End-to-end /query time', ['outcome'], buckets=B)
STAGE_LAT = Histogram('rag_stage_duration_seconds', 'Stage time seen by gateway', ['stage'], buckets=B)
QUERIES = Counter('rag_queries_total', 'Queries by outcome', ['outcome'])
ABSTAIN_MSG = "I don't have enough information in the policy documents to answer that."


class QueryRequest(BaseModel):
    question: str
    top_k: int = 5
    collection: str | None = None
    generate: bool = True  # False = retrieval only, used by the Day 2 experiments (no LLM tokens)


@app.post('/query')
def query(req: QueryRequest):
    rid = request_id_var.get()
    headers = {'X-Request-ID': rid}
    t0 = time.perf_counter()
    gen_ms = 0.0
    try:
        r = http.post('http://retrieval:8000/retrieve', headers=headers, timeout=15,
                      json={'query': req.question, 'top_k': req.top_k, 'collection': req.collection})
        r.raise_for_status()
        ret = r.json()
        t1 = time.perf_counter()
        STAGE_LAT.labels('embed_retrieve').observe(t1 - t0)
        if not req.generate:
            answer, citations, abstained = '', [], ret['abstain']
        elif ret['abstain']:
            answer, citations, abstained = ABSTAIN_MSG, [], True
        else:
            g = http.post('http://generation:8000/generate', headers=headers, timeout=60,
                          json={'query': req.question, 'chunks': ret['chunks']})
            g.raise_for_status()
            gen = g.json()
            gen_ms = (time.perf_counter() - t1) * 1000
            STAGE_LAT.labels('generate').observe(gen_ms / 1000)
            answer, citations = gen['answer'], gen['citations']
            abstained = 'enough information in the policy documents' in answer
    except httpx.HTTPError as e:
        QUERIES.labels('error').inc()
        QUERY_LAT.labels('error').observe(time.perf_counter() - t0)
        log.error('query failed', extra={'error': type(e).__name__})
        raise HTTPException(503, 'Service temporarily unavailable. Please retry.')
    total = time.perf_counter() - t0
    if not req.generate:
        outcome = 'retrieval_only'
    else:
        outcome = 'abstained' if abstained else 'answered'
    QUERIES.labels(outcome).inc()
    QUERY_LAT.labels(outcome).observe(total)
    return {'request_id': rid, 'answer': answer, 'citations': citations, 'abstained': abstained,
            'contexts': [c['text'] for c in ret['chunks']],
            'retrieved': [{'file_name': c['file_name'], 'page': c['page'], 'score': c['score']}
                          for c in ret['chunks']],
            'latency_ms': {'embed_retrieve': round((t1 - t0) * 1000, 1),
                           'generate': round(gen_ms, 1), 'total': round(total * 1000, 1)}}
