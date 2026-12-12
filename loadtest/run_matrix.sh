#!/usr/bin/env bash
# Linux/macOS version of run_matrix.ps1.
# Runs 15 load tests: 1, 2 and 4 replicas x 1, 10, 25, 50 and 100 users (about 50 minutes).
# The generation service must point at the mock LLM first:
#   set LLM_BASE_URL=http://mock-llm:8000/v1 in .env, then: docker compose up -d --force-recreate generation
# Run from the repo root:  bash loadtest/run_matrix.sh
set -u
USERS="${USERS:-1 10 25 50 100}"
REPLICAS="${REPLICAS:-1 2 4}"
DURATION="${DURATION:-60s}"
mkdir -p loadtest/results
for r in $REPLICAS; do
  echo "=== scaling to $r replica(s) ==="
  docker compose up -d --no-recreate --scale gateway=$r --scale retrieval=$r --scale embedding=$r --scale generation=$r
  sleep 90   # new embedding replicas need time to load the model and pass their health check
  for u in $USERS; do
    echo "--- $r replica(s), $u user(s), started $(date +%H:%M:%S) ---"
    ( sleep 50; docker stats --no-stream --format '{{.Name}},{{.CPUPerc}},{{.MemUsage}}' > "loadtest/results/stats_r${r}_u${u}.csv" ) &
    stats_pid=$!
    spawn=$(( u < 10 ? u : 10 ))
    python3 -m locust -f loadtest/locustfile.py --host http://localhost:8080 --headless \
      -u "$u" -r "$spawn" -t "$DURATION" --csv "loadtest/results/r${r}_u${u}" --only-summary
    wait $stats_pid
    sleep 15
  done
done
echo "=== back to 2 replicas ==="
docker compose up -d --no-recreate --scale gateway=2 --scale retrieval=2 --scale embedding=2 --scale generation=2
echo "Done. Now run: python3 loadtest/plot_results.py"
