#!/usr/bin/env bash
# Short load test against the REAL LLM (Groq), reported separately from the mock-LLM matrix.
# generation must point at Groq: LLM_BASE_URL=https://api.groq.com/openai/v1 in .env, then
#   docker compose up -d --force-recreate generation
# Run from the repo root:  bash loadtest/run_real.sh
set -u
mkdir -p loadtest/results/real
for u in 1 5; do
  echo "--- real LLM, $u user(s), started $(date +%H:%M:%S) ---"
  ( sleep 50; docker stats --no-stream --format '{{.Name}},{{.CPUPerc}},{{.MemUsage}}' > "loadtest/results/real/stats_r2_u${u}.csv" ) &
  stats_pid=$!
  python3 -m locust -f loadtest/locustfile.py --host http://localhost:8080 --headless \
    -u "$u" -r "$u" -t 60s --csv "loadtest/results/real/r2_u${u}" --only-summary
  wait $stats_pid
  sleep 60   # let the Groq per-minute token budget refill
done
echo "Done. Now run: RES=loadtest/results/real python3 loadtest/plot_results.py"
