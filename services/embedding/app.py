import os
import time

from prometheus_client import Counter, Histogram
from pydantic import BaseModel
from sentence_transformers import SentenceTransformer

from common.service import create_app

app = create_app('embedding')
model = SentenceTransformer(os.environ['EMBEDDING_MODEL'], trust_remote_code=True)

LATENCY = Histogram('embedding_latency_seconds', 'Time to embed one request', ['kind'])
TEXTS = Counter('embedding_texts_total', 'Texts embedded', ['kind'])


class EmbedRequest(BaseModel):
    texts: list[str]
    is_query: bool = False


@app.post('/embed')
def embed(req: EmbedRequest):
    kind = 'query' if req.is_query else 'document'
    prefix = 'search_query: ' if req.is_query else 'search_document: '
    start = time.perf_counter()
    # small batches keep memory bounded for 1,024-token chunks (attention memory grows with length squared)
    vecs = model.encode([prefix + t for t in req.texts], batch_size=4,
                        normalize_embeddings=True).tolist()
    LATENCY.labels(kind).observe(time.perf_counter() - start)
    TEXTS.labels(kind).inc(len(req.texts))
    return {'vectors': vecs, 'dim': len(vecs[0]) if vecs else 0}