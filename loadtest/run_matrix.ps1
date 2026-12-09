$users = 1, 10, 25, 50, 100
foreach ($r in 1, 2, 4) {
  docker compose up -d --no-recreate --scale gateway=$r --scale retrieval=$r --scale embedding=$r --scale generation=$r
  Start-Sleep -Seconds 60
  foreach ($u in $users) {
    $stats = Start-Job { Start-Sleep 60; docker stats --no-stream --format "{{.Name}},{{.CPUPerc}},{{.MemUsage}}" }
    python -m locust -f loadtest/locustfile.py --host http://localhost:8080 --headless -u $u -r ([Math]::Min($u, 10)) -t 2m --csv "loadtest/results/r${r}_u${u}" --only-summary
    Receive-Job $stats -Wait | Out-File "loadtest/results/stats_r${r}_u${u}.csv"
    Start-Sleep -Seconds 20
  }
}
