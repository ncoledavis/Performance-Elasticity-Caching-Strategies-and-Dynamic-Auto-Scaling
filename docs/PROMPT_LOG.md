# AI Prompt Log

Paste your own prompts and the AI's responses here. Keep it accurate to your session.

## Prompt 1 (initial draft)

Act as a senior cloud infrastructure and scalability architect. Build a small
auto-scaling web app with an external Redis cache, using Python FastAPI and
Docker Compose (not Kubernetes). It must run on macOS with Docker Desktop.

## Services
1. app (FastAPI, Python 3.12, non-root user)
   - GET /api/data/{id}: simulates a 500 ms database query using the
     Cache-Aside pattern with an external Redis.
       * Hit: return the cached value with header `X-Cache: HIT`.
       * Miss: run the slow query, then `SET key value EX 60`, and return
         `X-Cache: MISS`.
       * If Redis is down, fail open: serve from the slow path with
         `X-Cache: BYPASS`, and log a warning. Do not return a 500.
   - GET /api/compute?n=...: an uncached, CPU-bound endpoint (cap n) used to
     drive CPU load for the autoscaler.
   - GET /healthz: pings Redis and returns 503 if it is unreachable.
   - Add an `X-Served-By: <hostname>` header to show which replica answered.
   - Use redis-py asyncio with ONE bounded connection pool (max 50) and
     connect/socket timeouts. Pin dependency versions.
2. redis: redis:7-alpine with `maxmemory 128mb` and `allkeys-lru`, plus a
   healthcheck.
3. lb: nginx on host port 8088 that load-balances across all `app` replicas.
   It must pick up newly scaled replicas: use Docker's resolver
   (127.0.0.11, short `valid=`) and a variable in `proxy_pass` so DNS is
   re-resolved per request.

## Auto-scaling (Docker Compose, Option B)
- Compose `app` service: no `container_name` and no fixed host port (both
  block `--scale`). 2 replicas by default, with `cpus: "0.5"` and a memory
  limit. The CPU limit is the baseline for utilization.
- Write `autoscaler/autoscaler.py`, run on the host. Use the Kubernetes HPA
  formula `desired = ceil(current * avg_cpu_util / target)`:
    * target 50% CPU, min 2, max 6, 10% tolerance
    * utilization = container CPU% / (cpu limit * 100), read from `docker stats`
    * scale up with a 15 s cooldown
    * scale down only to the highest recommendation seen in a 120 s
      stabilization window, to prevent flapping
    * scale with `docker compose up -d --no-recreate --no-build --scale app=N app`
    * print one log line every 5 s: replicas, cpu%, desired, action
    * all values configurable by CLI flags

## Load test
- `load/k6.js`: ramp to 40 virtual users over 30 s, hold for 2 min, then drop
  to 0. Mostly hit /api/compute, with some /api/data/{random 0-19}.
- Show how to run k6 through Docker with the script piped on stdin.

## Environment gotchas (handle these up front)
- My project folder path contains spaces and a colon. Do NOT use bind mounts
  or `-v` with project paths. Bake the nginx config into an image and pass
  scripts through stdin.
- Port 8080 may be taken, so use 8088.

## Deliverables
Source code, Dockerfiles, docker-compose.yml, nginx config, autoscaler, load
script, `.gitignore`, and a README with an architecture diagram and the exact
commands for these QA checks:
1. Cache MISS (~500 ms) vs HIT (<15 ms), plus `redis-cli --scan` and `TTL`.
2. Load test: replicas scale from 2 to 6.
3. After load stops: capacity is held through the stabilization window, then
   returns to 2.
4. Health check and logs with no Redis errors.

## Verify before you finish
Actually run it: build the stack, show the MISS then HIT with timings, confirm
a key written by one replica is a HIT on another, run the load test and show
the autoscaler log scaling up and then down. Fix anything that fails and tell
me what you changed.

A mostly finished project with slight issues on formatting for testing

## Prompt 2 (audit follow-ups / fixes)
<prompt>
Clean up the testing errors that we can see in the terminal
**Response summary:** The prompts worked moving forward.

## Notes

