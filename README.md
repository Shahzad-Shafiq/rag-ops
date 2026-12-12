# RAGOps: Scalable RAG for UBL Insurers Policy Q&A

MLOps Assignment 03. Group: Muhammad Shahzad Shafiq (BSDSF23M045) and Amir (BSDSF23M022).

A question-answering system over UBL Insurers policy wording PDFs. It answers only from the documents, cites file and page, and abstains when the documents don't contain the answer. Every component runs in its own container and can be scaled, monitored and tested independently.

**Live monitoring (Grafana, read-only):** https://rag-grafana-demo-lahore.trycloudflare.com — published via a Cloudflare tunnel from the demo laptop. Dashboard: RAG folder → RAG System; logs: Explore → Loki.

## Architecture

```mermaid
flowchart LR
  U[Client / Locust] --> N[nginx :8080<br/>load balancer]
  N -->|/query| G[gateway x2]
  N -->|/ingest| IA[ingestion-api]
  G --> R[retrieval x2]
  G --> GEN[generation x2]
  R --> E[embedding x2<br/>nomic-embed-text-v1.5]
  R --> Q[(Qdrant cluster<br/>3 nodes, 3 shards,<br/>replication factor 2)]
  GEN --> L[Groq API<br/>or mock-llm]
  IA --> RQ[(Redis queue)]
  RQ --> IW[ingestion-worker x2]
  IW --> E
  IW --> Q
  subgraph Monitoring
    PR[Prometheus] --> GF[Grafana]
    PT[Promtail] --> LK[Loki] --> GF
    CA[cAdvisor] --> PR
  end
```

A PNG copy is in `docs/architecture.png`.

| Service | Role | Replicas | Port inside Docker |
| --- | --- | --- | --- |
| nginx | Load balancer, the only public entry point | 1 | 80 (host 8080) |
| gateway | `/query`: calls retrieval, then generation; abstains when retrieval finds nothing relevant | 2 | 8000 |
| retrieval | Embeds the question, searches Qdrant, applies the score threshold | 2 | 8000 |
| embedding | `nomic-ai/nomic-embed-text-v1.5` (768 dimensions, 8,192-token input) | 2 | 8000 |
| generation | LLM call with a 15 s timeout and at most 3 attempts (1–8 s backoff), token and cost metrics, citations | 2 | 8000 |
| mock-llm | OpenAI-compatible fake LLM for infrastructure load tests | 1 | 8000 |
| ingestion-api | Upload or scan PDFs, SHA-256 duplicate check, queue jobs | 1 | 8000 |
| ingestion-worker | Parse, chunk, embed, upsert into Qdrant | 2 | 9100 (metrics) |
| qdrant-1/2/3 | Vector database cluster | 3 nodes | 6333 (host 6333 for node 1) |
| redis | Ingestion queue and duplicate locks | 1 | 6379 |
| prometheus, grafana, loki, promtail, cadvisor | Metrics, dashboards, logs, container resources | 1 each | 9090, 3000, 3100 |

## Installation and deployment

Prerequisites: Docker with Docker Compose v2 (Linux server or Docker Desktop with the WSL 2 backend; at least 8 GB memory for the default stack, 16 GB for the 4-replica load tests), Git, Python 3.10+ (only for the test scripts), a Groq API key. Set `GRAFANA_PASSWORD` in `.env` (Compose refuses to start without it). In `.env`, `LLM_MODEL=openai/gpt-oss-20b`; for the Ragas judge also set `JUDGE_BASE_URL`, `JUDGE_MODEL=openai/gpt-oss-120b`, `JUDGE_REASONING_EFFORT=low`, `JUDGE_API_KEY` and `JUDGE_API_KEY_2`.

```
git clone https://github.com/Shahzad-Shafiq/rag-ops.git
cd rag-ops
cp .env.example .env          # Windows PowerShell: Copy-Item .env.example .env
# edit .env: put your Groq key in GROQ_API_KEY and choose GRAFANA_PASSWORD
docker compose up --build -d
```

The first build takes 10–15 minutes (it downloads CPU-only PyTorch and the embedding model). `init-qdrant` creates the collection automatically and exits with code 0.

Index the policy PDFs in `data/raw` (one time; already indexed files are skipped):

```
curl -X POST http://localhost:8080/ingest/scan
```

| What | Address |
| --- | --- |
| API (through nginx) | http://localhost:8080 |
| Grafana | http://localhost:3000 |
| Prometheus | http://localhost:9090 |
| Qdrant dashboard | http://localhost:6333/dashboard |

Scale any stateless service: `docker compose up -d --no-recreate --scale retrieval=4`.

## API documentation

All requests go through nginx on port 8080. Every response carries an `X-Request-ID` header that also appears in every log line of that request.

### `POST /query`

```json
{"question": "Does motor insurance cover damage caused by flooding?", "top_k": 5}
```

Optional fields: `collection` (Qdrant collection, default from `.env`), `generate` (false = retrieval only, used by the experiments).

Response:

```json
{
  "request_id": "0b6c...",
  "answer": "Yes ... [1]",
  "citations": [{"ref": 1, "file_name": "motor_private_car.pdf", "page": 4, "section": "Cover"}],
  "abstained": false,
  "contexts": ["..."],
  "retrieved": [{"file_name": "motor_private_car.pdf", "page": 4, "score": 0.71}],
  "latency_ms": {"embed_retrieve": 85.2, "generate": 910.4, "total": 1001.3}
}
```

When the documents don't contain the answer, `abstained` is `true` and the answer is "I don't have enough information in the policy documents to answer that." When a downstream service or the LLM fails after its retries, the API returns HTTP 503 with a short message.

### `POST /ingest` and `POST /ingest/scan`

`/ingest` takes a multipart PDF upload (`file`). `/ingest/scan` queues every PDF in `data/raw`. Both accept optional query parameters `collection`, `size` (chunk size in tokens) and `overlap` (tokens). Response per file: `{"file": "...", "status": "queued" | "duplicate", "file_hash": "<sha256>"}`.

### Internal endpoints

| Service | Endpoint | Purpose |
| --- | --- | --- |
| embedding | `POST /embed` `{"texts": [...], "is_query": bool}` | Vectors |
| retrieval | `POST /retrieve` `{"query", "top_k", "collection"}` | Chunks, scores, abstain flag |
| generation | `POST /generate` `{"query", "chunks"}` | Answer, citations, tokens, cost |
| every service | `GET /health`, `GET /metrics` | Health check, Prometheus metrics |

## Dataset

UBL Insurers policy wordings, downloaded from https://ublinsurers.com/media/policy-wordings on 2026-12-10. The exact snapshot (file names and SHA-256 hashes) is in [`data/MANIFEST.md`](data/MANIFEST.md). Three scanned PDFs (`health_domestic.pdf`, `home_householder.pdf`, `motor_private_car.pdf`) were made searchable with OCRmyPDF (`--skip-text --deskew --rotate-pages`, language `eng`); the two travel PDFs already had a text layer.

## Evaluation

- Questions and verified reference answers: [`eval/dataset.jsonl`](eval/dataset.jsonl) (50 questions: 15 simple, 10 complex, 10 cross-document, 5 exclusions, 5 unanswerable, 5 irrelevant), each with file and page references.
- Results table: [`eval/results/summary.md`](eval/results/summary.md); charts in `eval/results/`.

Reproduce:

```
python3 eval/collect.py R_c512_o10_k5 insurance_c512_o10 5 --retrieval-only
python3 eval/collect.py A_c512_o10_k5 insurance_c512_o10 5 --sleep 25
docker compose --profile tools run --rm ragas python eval/run_ragas.py A_c512_o10_k5 --llm-context --max 10 --resume
python3 eval/summarize.py
```

## Load testing

Locust scripts in `loadtest/`. `loadtest/run_matrix.sh` (Linux) or `loadtest/run_matrix.ps1` (Windows) runs 1, 10, 25, 50 and 100 users against 1, 2 and 4 replicas using the mock LLM; `loadtest/run_real.sh` runs 1 and 5 users against the real Groq LLM, reported separately in `loadtest/results/real/`. Results: [`loadtest/results/summary.md`](loadtest/results/summary.md) and `loadtest/results/chart_*.png`. Groq rate limits: [`docs/llm-limits.md`](docs/llm-limits.md).

## Monitoring and alerts

Grafana dashboard "RAG System" (throughput, P50/P95/P99 latency, per-stage latency, error and abstention rate, CPU and memory per service, tokens, cost, ingestion rate, Qdrant statistics, replicas, alerts, logs). Alert rules in `infra/prometheus/alerts.yml`: HighP95Latency, HighErrorRate, ServiceDown, GatewayUnavailable, IngestionFailures.

## Failure tests

Summary and evidence: [`docs/failure-tests.md`](docs/failure-tests.md).

## Technical report

[`docs/REPORT.md`](docs/REPORT.md) (PDF: `docs/REPORT.pdf`).

## Repository structure

```
common/      shared logging, request IDs, health and metrics
services/    embedding, ingestion, retrieval, generation, gateway, mock_llm
scripts/     init_qdrant.py, ask.py, make_dashboard.py, OCR and test helpers
infra/       nginx, prometheus (alerts), grafana (dashboards), promtail, ragas image
eval/        dataset, collection, Ragas scoring, results
loadtest/    Locust scripts and results
data/        policy PDFs and manifest
docs/        report, evidence screenshots, failure tests, LLM limits
```
