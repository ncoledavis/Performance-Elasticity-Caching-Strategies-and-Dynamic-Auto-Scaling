# Scalability & Resilience Audit

Audit of the code in this repo against the checklist. Edit the "AI draft" column to
reflect what your AI tool actually produced in your session. I did not know what your draft contained.

| Check | Requirement | Where it is met |
|---|---|---|
| External shared cache | No process-local `dict`/`Map`; use Redis | `app/main.py` uses `redis.asyncio`; no module-level cache dict. Verified: a key written by one replica is a HIT on another (`X-Served-By` differs). |
| TTL | Every key written with expiry | `cache.set(..., ex=CACHE_TTL_SECONDS)` (60 s). Verified with `redis-cli TTL`. Redis also has `maxmemory 128mb` + `allkeys-lru` as a backstop. |
| Resource limits | Autoscaler needs a CPU baseline | `deploy.resources.limits.cpus: "0.5"` in compose. The autoscaler divides CPU% by this limit, as an HPA divides by `requests.cpu`. A missing limit would make utilization meaningless (100% = one whole core). |
| Flapping | Cooldown / stabilization | Scale-up cooldown 15 s; scale-down uses a 120 s stabilization window (max recommendation). Observed: CPU fell to ~7% but 6 replicas were held until the window expired, then 2. |

## Issues found and fixed while building

1. **Bind mount with `:` in the path.** The project folder name contains `:`, so mounting `nginx.conf` failed. Fixed by baking the config into an image.
2. **Port 8080 was taken** by another container. Moved to 8088.
3. **Scalability blockers avoided:** no `container_name` and no fixed host port on `app` (either blocks `--scale`).
4. **nginx DNS caching.** nginx resolves upstream hostnames once at start, so new replicas would get no traffic. Fixed with `resolver 127.0.0.11 valid=2s` and a variable in `proxy_pass`.
5. **Redis outage.** The app falls back to the slow path with `X-Cache: BYPASS` instead of returning 500. Pool is bounded (50) with connect/socket timeouts.

## Known limitations

- Cache stampede: concurrent misses on the same key each run the slow query. A per-key lock would fix it; omitted for simplicity.
- The autoscaler runs on the host and is a single point of failure. In production use ASG target tracking or Kubernetes HPA.
- `docker stats` sampling takes about 2 s, so decisions lag the load slightly.
