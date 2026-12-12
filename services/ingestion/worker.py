import json
import os
import time
import uuid

import httpx
import redis
from prometheus_client import Counter, Histogram, start_http_server
from qdrant_client import models
from tenacity import retry, stop_after_attempt, wait_exponential

from common.logging_setup import get_logger
from common.qdrant_pool import QdrantPool
from services.ingestion.chunker import chunk_blocks
from services.ingestion.parser import parse_pdf

log = get_logger('ingestion-worker')
r = redis.Redis.from_url(os.environ['REDIS_URL'], socket_timeout=30, health_check_interval=30)
qd = QdrantPool(timeout=300)  # Qdrant can be slow while embedding uses the CPU
DOCS = Counter('ingest_documents_total', 'Documents processed', ['status'])
CHUNKS = Counter('ingest_chunks_total', 'Chunks indexed')
DOC_TIME = Histogram('ingest_document_seconds', 'Time to index one document')
POLICY_TYPES = ('motor', 'home', 'travel', 'health')


@retry(stop=stop_after_attempt(3), wait=wait_exponential(min=1, max=8), reraise=True)
def embed(texts, rid):
    resp = httpx.post('http://embedding:8000/embed', json={'texts': texts, 'is_query': False},
                      headers={'X-Request-ID': rid}, timeout=120)
    resp.raise_for_status()
    return resp.json()['vectors']


@retry(stop=stop_after_attempt(4), wait=wait_exponential(min=2, max=20), reraise=True)
def save_points(collection, points):
    # safe to retry: point IDs are uuid5(doc_id:chunk_index), so a repeat overwrites
    qd.call(lambda c: c.upsert(collection, points=points, wait=True))


def already_indexed(job) -> bool:
    flt = models.Filter(must=[models.FieldCondition(key='doc_id',
                                                    match=models.MatchValue(value=job['doc_id']))])
    return qd.call(lambda c: c.count(job['collection'], count_filter=flt, exact=True)).count > 0


def process(job, rid):
    if already_indexed(job):  # second safety net, in case Redis lost its data
        log.info('duplicate in qdrant, skipped', extra={'doc_id': job['doc_id'], 'request_id': rid})
        return 0
    policy_type = job['file_name'].split('_')[0].lower()
    if policy_type not in POLICY_TYPES:
        policy_type = 'other'
    chunks = chunk_blocks(parse_pdf(job['path']), job['size'], job['overlap'])
    for i in range(0, len(chunks), 16):
        batch = chunks[i:i + 16]
        vectors = embed([c['text'] for c in batch], rid)
        points = [models.PointStruct(
            id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"{job['doc_id']}:{c['chunk_index']}")),
            vector=v,
            payload={'doc_id': job['doc_id'], 'file_name': job['file_name'], 'policy_type': policy_type,
                     'page': c['page'], 'section': c['section'], 'chunk_index': c['chunk_index'],
                     'text': c['text']}) for c, v in zip(batch, vectors)]
        save_points(job['collection'], points)
        CHUNKS.inc(len(points))
    return len(chunks)


if __name__ == '__main__':
    start_http_server(9100)  # Prometheus scrapes the worker here
    log.info('worker started')
    while True:
        item = r.blpop('ingest_queue', timeout=10)  # wait at most 10 s, then loop again
        if item is None:
            continue
        _, raw = item
        job, rid = json.loads(raw), str(uuid.uuid4())
        lock = f"lock:{job['collection']}:{job['doc_id']}"
        start = time.perf_counter()
        try:
            n = process(job, rid)
            r.sadd(f"ingested:{job['collection']}", job['doc_id'])
            DOCS.labels('ok').inc()
            log.info('document indexed', extra={'request_id': rid, 'file_name': job['file_name'],
                                                'chunks': n,
                                                'duration_s': round(time.perf_counter() - start, 2)})
        except Exception as e:  # a bad file must never crash the worker
            DOCS.labels('failed').inc()
            r.rpush('ingest_failed', raw)
            log.error('ingestion failed', extra={'request_id': rid, 'file_name': job['file_name'],
                                                 'error': str(e), 'error_type': type(e).__name__,
                                                 'error_module': type(e).__module__})
        finally:
            DOC_TIME.observe(time.perf_counter() - start)
            r.delete(lock)