# Groq rate limits for openai/gpt-oss-20b

Source: Groq rate-limits documentation (console.groq.com/docs/rate-limits), Free Plan table, copied on 2026-12-10.
Our `.env` uses `LLM_MODEL=openai/gpt-oss-20b` (the guide's original choice was `llama-3.1-8b-instant`).
Before submitting, confirm these numbers on console.groq.com → Settings → Limits for our own organization.

| Limit | Value |
|---|---|
| Requests per minute | 30 |
| Requests per day | 1,000 |
| Tokens per minute | 8,000 |
| Tokens per day | 200,000 |

What this means for us: a RAG prompt with 5 chunks of 512 tokens is roughly 3,000 input tokens,
so the 8,000 tokens-per-minute limit allows only about 2–3 real queries per minute. Therefore:

- Day 2 load tests use the mock LLM (`LLM_BASE_URL=http://mock-llm:8000/v1`), so we measure our own system, not Groq's limits.
- The real LLM is used only for the 50-question evaluation (`eval/collect.py` waits 2 s between questions) and for small smoke tests.
- A 429 from Groq is retried by the generation service (3 attempts with exponential backoff); if it still fails the gateway returns 503 and `llm_errors_total{error="RateLimitError"}` increases.
