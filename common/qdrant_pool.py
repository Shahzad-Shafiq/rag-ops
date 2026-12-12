"""Qdrant access with failover across the cluster nodes.

QDRANT_URLS is a comma-separated list (e.g. http://qdrant-1:6333,http://qdrant-2:6333,http://qdrant-3:6333).
Every node of a Qdrant cluster can answer any request, so if one node is down the call is
retried on the next one. Falls back to QDRANT_URL when QDRANT_URLS is not set.
"""
import os

from qdrant_client import QdrantClient

from common.logging_setup import get_logger

log = get_logger('qdrant-pool')


class QdrantPool:
    def __init__(self, timeout: int = 10):
        raw = os.environ.get('QDRANT_URLS') or os.environ['QDRANT_URL']
        self.urls = [u.strip() for u in raw.split(',') if u.strip()]
        self.clients = [QdrantClient(url=u, timeout=timeout) for u in self.urls]

    def call(self, fn):
        """Run fn(client) on the first node that answers."""
        last = None
        for url, client in zip(self.urls, self.clients):
            try:
                return fn(client)
            except Exception as e:  # node down, DNS failure, timeout ...
                last = e
                log.warning('qdrant node failed, trying next node',
                            extra={'qdrant_url': url, 'error': type(e).__name__})
        raise last
