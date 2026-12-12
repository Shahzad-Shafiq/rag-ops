# Load-test results

Not generated yet. This file is overwritten by `python3 loadtest/plot_results.py` after
`bash loadtest/run_matrix.sh` (mock LLM, 1/2/4 replicas x 1/10/25/50/100 users), together with
`summary.csv` and the `chart_*.png` files. Real-LLM runs: `bash loadtest/run_real.sh`, then
`RES=loadtest/results/real python3 loadtest/plot_results.py` (written to `loadtest/results/real/`).
