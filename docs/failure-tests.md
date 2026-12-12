# Reliability and fault-tolerance tests

How the system handles each required failure scenario, and the exact command used to test it. Results are shown in the live demonstration; evidence files go to `docs/evidence/`.

| # | Scenario | How the design handles it | How to test it | Result |
| --- | --- | --- | --- | --- |
| 1 | Embedding replica fails | 2+ replicas behind Docker DNS; retrieval retries the embedding call up to 3 times, so the retry reaches a healthy replica | Locust 10 users for 2 min with the mock LLM; `docker kill rag-ops-embedding-1` after 40 s, `docker start rag-ops-embedding-1` after 80 s | <!-- requests / failures --> |
| 2 | Qdrant node fails | 3 shards with replication factor 2: every shard has a copy on another node; services fail over to the next node in `QDRANT_URLS` | `docker compose stop qdrant-1`, then `python3 eval/collect.py F_qdrant_down insurance_c512_o10 5 --retrieval-only`, then `docker compose start qdrant-1` | <!-- errors /50, recall vs baseline --> |
| 3 | LLM API unavailable | 15 s timeout, at most 3 attempts with 1–8 s backoff, then HTTP 503 "Service temporarily unavailable"; HighErrorRate alert | Set `LLM_BASE_URL=http://mock-llm:9999/v1`, recreate `generation`, run `python3 scripts/ask.py` | <!-- 503 after X s; alert fired --> |
| 4 | Invalid document uploaded | Worker catches the error, logs it with the request ID, stores the job in `ingest_failed` and keeps running | `echo hello > fake.pdf`; `curl.exe -X POST -F "file=@fake.pdf" http://localhost:8080/ingest`; `docker compose logs ingestion-worker` | <!-- Day 1: fill if tested --> |
| 5 | Duplicate document uploaded | SHA-256 check in Redis, lock per hash, Qdrant check, deterministic point IDs | Run `curl.exe -X POST http://localhost:8080/ingest/scan` twice | <!-- Day 1: fill if tested --> |
| 6 | High concurrent load | nginx spreads requests over replicas; timeouts give fast 503s instead of hangs | `loadtest/run_matrix.ps1` at 50 users on 1, 2 and 4 replicas | <!-- error rate and P95 --> |
| 7 | Relevant context unavailable | Score threshold abstains before the LLM; the prompt forces a fixed refusal sentence | The 10 unanswerable and irrelevant questions of `eval/dataset.jsonl` | <!-- X / 10 abstained --> |
| extra | Queries during ingestion | Ingestion runs in separate workers through a queue | Run `eval/collect.py` while a scan of a new collection is running | <!-- errors --> |

Retrieval and ingestion use `common/qdrant_pool.py`, which tries `qdrant-1`, `qdrant-2` and `qdrant-3` in order (`QDRANT_URLS`), so stopping any single node, including node 1, does not stop retrieval. Each failover is logged as `qdrant node failed, trying next node`.
