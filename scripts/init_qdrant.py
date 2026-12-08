import os
import sys
import time

import httpx
from qdrant_client import QdrantClient, models

url = os.environ['QDRANT_URL']
name = sys.argv[1] if len(sys.argv) > 1 else os.environ['QDRANT_COLLECTION']


def wait_for_peers(expected=3, tries=60):
    for _ in range(tries):
        try:
            peers = httpx.get(url + '/cluster', timeout=5).json()['result']['peers']
            if len(peers) >= expected:
                print('cluster peers:', len(peers))
                return
        except Exception as e:
            print('waiting for qdrant...', type(e).__name__)
        time.sleep(2)
    raise SystemExit('Qdrant cluster did not reach 3 peers')


wait_for_peers()
client = QdrantClient(url=url, timeout=30)
if not client.collection_exists(name):
    client.create_collection(
        collection_name=name,
        vectors_config=models.VectorParams(size=int(os.environ['EMBEDDING_DIM']),
                                           distance=models.Distance.COSINE),
        shard_number=3,        # spread over the 3 nodes
        replication_factor=2,  # each shard stored on 2 nodes
    )
    for field in ['doc_id', 'policy_type', 'file_name']:
        client.create_payload_index(name, field_name=field,
                                    field_schema=models.PayloadSchemaType.KEYWORD)
    print('created collection', name)
else:
    print('collection already exists', name)