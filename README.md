# Cache-Aside + Auto-Scaling (FastAPI, Redis, Docker Compose)

```mermaid
flowchart LR
    C["Client<br/>browser / curl / k6"] --> LB["nginx load balancer<br/>:8088"]
    LB --> A1["app replica 1"]
    LB --> A2["app replica 2"]
    LB --> AN["... up to 6"]
    A1 & A2 & AN -->|"GET / SET EX 60"| R[("Redis<br/>shared cache<br/>TTL 60s")]
    AS["autoscaler.py (host)<br/>target 50% CPU<br/>min 2, max 6"] -.->|"docker compose --scale app=N"| A2
    AS -.->|"reads docker stats"| A1
```

## Run

```bash
docker compose up -d --build        # redis + 2 app replicas + nginx on :8088
python3 autoscaler/autoscaler.py    # separate terminal; target 50% CPU, min 2, max 6
```

Port 8088 is used because 8080 is often taken. Change it in `docker-compose.yml` if needed.

## QA 1: cache miss vs hit

```bash
curl -s -o /dev/null -D - -w "time=%{time_total}s\n" localhost:8088/api/data/1   # X-Cache: MISS, ~0.5s
curl -s -o /dev/null -D - -w "time=%{time_total}s\n" localhost:8088/api/data/1   # X-Cache: HIT,  ~6ms
docker compose exec redis redis-cli --scan
docker compose exec redis redis-cli TTL data:1                                   # counts down from 60
```

`X-Served-By` shows which replica answered. A key written by one replica is a HIT on the others.

## QA 2 and 3: scale-up and scale-down

Terminal 1: `python3 autoscaler/autoscaler.py`
Terminal 2: `watch -n2 'docker compose ps app --format "{{.Name}} {{.Status}}"'`
Terminal 3, load (k6 through Docker; stdin is used because the project path contains a colon):

```bash
docker run --rm -i -e BASE_URL=http://host.docker.internal:8088 grafana/k6 run - < load/k6.js
```

Alternative: `npx autocannon -c 50 -d 90 "http://localhost:8088/api/compute?n=2000000"`

Observed run: 2 replicas, CPU 60% -> 3 replicas, then 6 (max) at ~90% CPU. After the load stopped, the autoscaler held 6 replicas for the 120 s stabilization window and then dropped to 2.

## QA 4: health and logs

- DevTools: open `http://localhost:8088/api/data/1` and check the Network tab for 200 and `X-Cache`.
- `curl localhost:8088/healthz`
- `docker compose logs app redis | grep -i error` should be empty.

## Autoscaler tuning

`--target 50 --min 2 --max 6 --up-cooldown 15 --down-window 120 --cpu-limit 0.5`
`--cpu-limit` must match `deploy.resources.limits.cpus` for `app`.
Algorithm: `desired = ceil(current * cpu_util / target)`, 10% tolerance. Scale-down uses the highest recommendation over the window, like the HPA stabilization window.

## Files

`app/main.py` (service), `docker-compose.yml`, `nginx/` (load balancer), `autoscaler/autoscaler.py`, `load/k6.js`, `docs/AUDIT.md`, `docs/PROMPT_LOG.md`.
