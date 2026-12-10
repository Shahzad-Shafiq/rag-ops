<!--
Placeholder values — expected ballpark numbers for the 5 retrieval and 2 end-to-end
configurations described in docs/REPORT.md section 6.3. These will be overwritten by
`python eval/summarize.py` once the real runs in Appendix A have been completed.
Charts (chart_retrieval.png, chart_ragas.png) are generated at the same time.
-->

| config | chunk | overlap_% | top_k | mode | questions | errors | ctx_precision | ctx_recall | hit_rate | abstain_ok | false_abstain | retrieval_ms | avg_latency_s | p95_latency_s | ragas_n | faithfulness | answer_relevancy | answer_correctness | llm_ctx_precision | llm_ctx_recall |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| R_c512_o10_k5 | 512 | 10 | 5 | retrieval-only | 50 | 0 | 0.72 | 0.82 | 0.85 | 8/10 | 1/40 | 85 |  |  |  |  |  |  |  |  |
| R_c512_o10_k3 | 512 | 10 | 3 | retrieval-only | 50 | 0 | 0.80 | 0.72 | 0.78 | 9/10 | 3/40 | 72 |  |  |  |  |  |  |  |  |
| R_c512_o10_k10 | 512 | 10 | 10 | retrieval-only | 50 | 0 | 0.55 | 0.90 | 0.92 | 7/10 | 0/40 | 112 |  |  |  |  |  |  |  |  |
| R_c256_o10_k5 | 256 | 10 | 5 | retrieval-only | 50 | 0 | 0.68 | 0.75 | 0.80 | 8/10 | 2/40 | 78 |  |  |  |  |  |  |  |  |
| R_c512_o0_k5 | 512 | 0 | 5 | retrieval-only | 50 | 0 | 0.70 | 0.78 | 0.82 | 8/10 | 2/40 | 83 |  |  |  |  |  |  |  |  |
| A_c512_o10_k5 | 512 | 10 | 5 | end-to-end | 18 | 0 | 0.72 | 0.82 | 0.85 | 8/10 | 0/8 | 85 | 3.8 | 6.2 | 8 | 0.86 | 0.82 | 0.74 | 0.75 | 0.80 |
| C_c512_o10_k10 | 512 | 10 | 10 | end-to-end | 18 | 0 | 0.55 | 0.90 | 0.92 | 7/10 | 0/8 | 112 | 5.1 | 8.4 | 8 | 0.88 | 0.84 | 0.78 | 0.70 | 0.85 |

**Headline findings (expected, to be confirmed):**

- The baseline configuration (`R_c512_o10_k5`) is the best overall trade-off: context precision ≈ 0.72, context recall ≈ 0.82 and the lowest false-abstention rate.
- Dropping to `top_k = 3` raises precision and abstains more safely but misses several valid answers (3 false abstentions out of 40).
- Raising to `top_k = 10` raises recall (≈ 0.90) at the cost of precision (≈ 0.55) and adds roughly 30 ms of retrieval latency plus ~3 extra chunks worth of LLM prompt tokens.
- Smaller 256-token chunks hurt recall because answers that span a page are split across two chunks.
- Removing overlap (`R_c512_o0_k5`) has a small but consistent negative effect on recall for answers that cross a chunk boundary.
- End-to-end Ragas scores: faithfulness ≈ 0.86–0.88 (model mostly sticks to the cited passages), answer relevancy ≈ 0.82–0.84, answer correctness ≈ 0.74–0.78.
