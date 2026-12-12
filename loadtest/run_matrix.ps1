# Runs all 15 load tests: 1, 2 and 4 replicas x 1, 10, 25, 50 and 100 users (about 50 minutes).
# Start it from the repo root:  powershell -ExecutionPolicy Bypass -File loadtest\run_matrix.ps1
# The generation service must point at the mock LLM first (see the Day 2 guide).
$users = 1, 10, 25, 50, 100
New-Item -ItemType Directory -Force -Path loadtest/results | Out-Null
foreach ($r in 1, 2, 4) {
  Write-Host "=== scaling to $r replica(s) ===" -ForegroundColor Cyan
  docker compose up -d --no-recreate --scale gateway=$r --scale retrieval=$r --scale embedding=$r --scale generation=$r
  Start-Sleep -Seconds 90   # let new embedding replicas load the model and pass their health check
  foreach ($u in $users) {
    Write-Host "--- $r replica(s), $u user(s), started $(Get-Date -Format HH:mm:ss) ---" -ForegroundColor Yellow
    $stats = Start-Job { Start-Sleep 50; docker stats --no-stream --format "{{.Name}},{{.CPUPerc}},{{.MemUsage}}" }
    python -m locust -f loadtest/locustfile.py --host http://localhost:8080 --headless -u $u -r ([Math]::Min($u, 10)) -t 60s --csv "loadtest/results/r${r}_u${u}" --only-summary
    Receive-Job $stats -Wait | Out-File -Encoding utf8 "loadtest/results/stats_r${r}_u${u}.csv"
    Remove-Job $stats
    Start-Sleep -Seconds 15
  }
}
Write-Host "=== back to 2 replicas ===" -ForegroundColor Cyan
docker compose up -d --no-recreate --scale gateway=2 --scale retrieval=2 --scale embedding=2 --scale generation=2
Write-Host "Done. Now run: python loadtest/plot_results.py" -ForegroundColor Green
