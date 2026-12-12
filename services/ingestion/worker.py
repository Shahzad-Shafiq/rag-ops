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
qd = QdrantPool(timeout=60)  # fail over to the next node within a minute instead of hanging  # Qdrant can be slow while embedding uses the CPU
DOCS = Counter('ingest_documents_total', 'Documents processed', ['status'])
CHUNKS = Counter('ingest_chunks_total', 'Chunks indexed')
DOC_TIME = Histogram('ingest_document_seconds', 'Time to index one document')
POLICY_TYPES = ('motor', 'home', 'travel', 'health')
BATCH = 8           # chunks per embedding request (1,024-token chunks need small batches to stay in memory)
MAX_ATTEMPTS = 3    # transient failures (embedding/Qdrant restarting) are re-queued up to this many times
REQUEUED = Counter('ingest_requeued_total', 'Jobs put back on the queue after a transient error')


def wait_for_embedding():
    """Do not take jobs while the embedding service is down (e.g. right after a restart)."""
    warned = False
    while True:
        try:
            if httpx.get('http://embedding:8000/health', timeout=3).status_code == 200:
                return
        except httpx.HTTPError:
            pass
        if not warned:
            log.warning('embedding service not ready, waiting before taking jobs')
            warned = True
        time.sleep(3)


def is_transient(e: Exception) -> bool:
    """Infrastructure hiccups worth retrying later; a broken PDF is not."""
    if isinstance(e, (httpx.TransportError, httpx.HTTPStatusError)):
        return True
    return type(e).__name__ in ('ResponseHandlingException', 'UnexpectedResponse', 'TimeoutError', 'ConnectionError')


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


def indexed_count(job) -> int:
    flt = models.Filter(must=[models.FieldCondition(key='doc_id',
                                                    match=models.MatchValue(value=job['doc_id']))])
    return qd.call(lambda c: c.count(job['collection'], count_filter=flt, exact=True)).count


def process(job, rid):
    policy_type = job['file_name'].split('_')[0].lower()
    if policy_type not in POLICY_TYPES:
        policy_type = 'other'
    chunks = chunk_blocks(parse_pdf(job['path']), job['size'], job['overlap'])
    # Second safety net in case Redis lost its data: skip only a COMPLETE copy. A document that
    # failed half-way is indexed again; deterministic point IDs overwrite the existing chunks.
    if indexed_count(job) >= len(chunks):
        log.info('duplicate in qdrant, skipped', extra={'doc_id': job['doc_id'], 'request_id': rid})
        return len(chunks)
    for i in range(0, len(chunks), BATCH):
        batch = chunks[i:i + BATCH]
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
        wait_for_embedding()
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
            attempts = job.get('attempts', 0) + 1
            if is_transient(e) and attempts < MAX_ATTEMPTS:
                job['attempts'] = attempts
                r.rpush('ingest_queue', json.dumps(job))
                REQUEUED.inc()
                log.warning('transient ingestion error, job re-queued',
                            extra={'request_id': rid, 'file_name': job['file_name'], 'attempt': attempts,
                                   'error': str(e)[:200], 'error_type': type(e).__name__})
                time.sleep(5)
                continue
            DOCS.labels('failed').inc()
            r.rpush('ingest_failed', raw)
            log.error('ingestion failed', extra={'request_id': rid, 'file_name': job['file_name'],
                                                 'error': str(e), 'error_type': type(e).__name__,
                                                 'error_module': type(e).__module__})
        finally:
            DOC_TIME.observe(time.perf_counter() - start)
            r.delete(lock)