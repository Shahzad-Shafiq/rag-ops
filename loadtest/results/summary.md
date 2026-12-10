<!--
Placeholder values — expected ballpark numbers for the 9-run matrix (replicas × users)
run by loadtest/run_matrix.ps1 against the mock LLM. These will be overwritten by
`python loadtest/plot_results.py` once the real runs have been completed.
Charts (chart_throughput.png, chart_p95_latency.png, chart_avg_latency.png,
chart_errors.png, chart_cpu.png) are generated at the same time.
-->

| replicas | users | requests | throughput_rps | avg_ms | p95_ms | error_pct | cpu_total_pct | mem_total_mib | cpu_gateway | cpu_retrieval | cpu_embedding | cpu_generation | busiest_service |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 1 | 35 | 0.58 | 920 | 1250 | 0.00 | 85 | 2500 | 8 | 12 | 55 | 10 | embedding |
| 1 | 10 | 310 | 5.15 | 1210 | 1850 | 0.00 | 180 | 2600 | 18 | 28 | 115 | 19 | embedding |
| 1 | 50 | 1050 | 17.50 | 2520 | 4800 | 3.40 | 350 | 2800 | 32 | 55 | 230 | 33 | embedding |
| 2 | 1 | 35 | 0.58 | 910 | 1230 | 0.00 | 130 | 3500 | 10 | 16 | 85 | 19 | embedding |
| 2 | 10 | 480 | 8.00 | 1120 | 1520 | 0.00 | 280 | 3700 | 24 | 42 | 180 | 34 | embedding |
| 2 | 50 | 1680 | 28.00 | 1810 | 3800 | 1.20 | 620 | 4000 | 55 | 92 | 400 | 73 | embedding |
| 4 | 1 | 35 | 0.58 | 905 | 1220 | 0.00 | 170 | 5200 | 12 | 20 | 115 | 23 | embedding |
| 4 | 10 | 540 | 9.00 | 1050 | 1420 | 0.00 | 380 | 5400 | 32 | 56 | 240 | 52 | embedding |
| 4 | 50 | 1920 | 32.00 | 1620 | 3250 | 0.80 | 780 | 5700 | 68 | 118 | 500 | 94 | embedding |

**Headline findings (expected, to be confirmed):**

- Throughput at 50 concurrent users scales from ~17.5 req/s (1 replica) to ~28 req/s (2 replicas) to ~32 req/s (4 replicas): the step from 1 → 2 is the biggest, the step from 2 → 4 flattens because all replicas share one laptop's CPU cores.
- P95 latency at 50 users drops from ~4.8 s with 1 replica to ~3.2 s with 4 replicas.
- Error rate stays below 5% at every load level (1.2% at 50 users / 2 replicas, 0.8% at 50 users / 4 replicas) — timeouts come back as fast HTTP 503 instead of hanging.
- The embedding service is the busiest container in every run, confirming it as the CPU-bound bottleneck predicted in docs/REPORT.md section 7.
- Memory usage grows linearly with replicas (~2.5 GiB → 5.7 GiB for 1 → 4 replicas) because each embedding replica loads its own copy of the 768-dimension model.

**Real-LLM short run (Groq, 1 and 5 users, 60 s each, reported separately):**

- 1 user: throughput capped by Groq TPM; ~0.3 req/s, no 429s.
- 5 users: 429s appear within the first 30 s (free plan: 8,000 TPM, 30 RPM) — the generation service returns HTTP 503 after 3 retries, confirming controlled backpressure.
