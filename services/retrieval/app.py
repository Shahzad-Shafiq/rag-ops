import os
import re
import time

import httpx
from prometheus_client import Counter, Histogram
from pydantic import BaseModel
from qdrant_client import models
from tenacity import retry, stop_after_attempt, wait_exponential

from common.logging_setup import get_logger, request_id_var
from common.qdrant_pool import QdrantPool
from common.service import create_app

app = create_app('retrieval')
log = get_logger('retrieval')
qd = QdrantPool(timeout=10)  # fails over to the next Qdrant node if one is down

B = [0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2, 5]
EMB_LAT = Histogram('query_embedding_latency_seconds', 'Query embedding time', buckets=B)
RET_LAT = Histogram('retrieval_latency_seconds', 'Qdrant search time', buckets=B)
TOP_SCORE = Histogram('retrieval_top_score', 'Best score per query',
                      buckets=[0.3, 0.4, 0.5, 0.55, 0.6, 0.65, 0.7, 0.8, 0.9, 1])
ABSTAIN = Counter('retrieval_abstain_total', 'Queries below the score threshold')


# Words in a question that name a policy type. If a question names one or more types,
# search only those policies (the payload field policy_type is set at ingestion).
POLICY_WORDS = {
    'motor': r'\b(motor|car|cars|vehicle|vehicles|driver|driving)\b',
    'home': r'\b(home|house|household|householder|burglary|building)\b',
    'travel': r'\b(travel|trip|trips|flight|flights|baggage|luggage|journey)\b',
    'health': r'\b(health|muhafiz|personal accident|accident insurance|accident policy)\b',
}


def policy_types(question: str) -> list[str]:
    q = question.lower()
    return [t for t, pattern in POLICY_WORDS.items() if re.search(pattern, q)]


class RetrieveRequest(BaseModel):
    query: str
    top_k: int = int(os.environ.get('TOP_K', 5))
    collection: str | None = None
    score_threshold: float | None = None
    policy_filter: bool = True  # Day 2: set False to compare against unfiltered search


@retry(stop=stop_after_attempt(3), wait=wait_exponential(min=0.2, max=2), reraise=True)
def embed_query(text: str) -> list[float]:
    r = httpx.post('http://embedding:8000/embed',
                   json={'texts': [text], 'is_query': True},
                   headers={'X-Request-ID': request_id_var.get()}, timeout=5)
    r.raise_for_status()
    return r.json()['vectors'][0]


@app.post('/retrieve')
def retrieve(req: RetrieveRequest):
    t0 = time.perf_counter()
    vector = embed_query(req.query)
    t1 = time.perf_counter()
    EMB_LAT.observe(t1 - t0)
    types = policy_types(req.query) if req.policy_filter else []
    flt = None
    if types:
        flt = models.Filter(must=[models.FieldCondition(key='policy_type', match=models.MatchAny(any=types))])
    collection = req.collection or os.environ['QDRANT_COLLECTION']
    points = qd.call(lambda c: c.query_points(collection, query=vector, query_filter=flt,
                                              limit=req.top_k, with_payload=True).points)
    RET_LAT.observe(time.perf_counter() - t1)
    chunks = [{**p.payload, 'score': round(p.score, 4)} for p in points]
    top = chunks[0]['score'] if chunks else 0.0
    threshold = req.score_threshold if req.score_threshold is not None else float(os.environ['SCORE_THRESHOLD'])
    abstain = top < threshold
    TOP_SCORE.observe(top)
    if abstain:
        ABSTAIN.inc()
    log.info('retrieved', extra={'top_score': top, 'abstain': abstain, 'policy_filter': types,
                                 'files': sorted({c['file_name'] for c in chunks}),
                                 'doc_ids': sorted({c['doc_id'][:12] for c in chunks if c.get('doc_id')}),
                                 'n_chunks': len(chunks)})
    return {'chunks': chunks, 'abstain': abstain, 'top_score': top}