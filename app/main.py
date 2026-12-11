import asyncio
import json
import logging
import os
import socket
import time

import redis.asyncio as redis
from fastapi import FastAPI, Response
from redis.exceptions import RedisError

REDIS_URL = os.getenv("REDIS_URL", "redis://redis:6379/0")
CACHE_TTL_SECONDS = int(os.getenv("CACHE_TTL_SECONDS", "60"))
SIMULATED_DB_DELAY = float(os.getenv("SIMULATED_DB_DELAY", "0.5"))

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("app")

# One shared, bounded connection pool per process. Timeouts keep a slow Redis
# from pinning request handlers.
pool = redis.BlockingConnectionPool.from_url(
    REDIS_URL,
    max_connections=50,
    timeout=2,  # seconds to wait for a free pooled connection
    socket_connect_timeout=1,
    socket_timeout=1,
    decode_responses=True,
)
cache = redis.Redis(connection_pool=pool)

app = FastAPI(title="Cached, auto-scaled API")
HOSTNAME = socket.gethostname()


async def slow_db_query(item_id: int) -> dict:
    """Stand-in for an expensive database query."""
    await asyncio.sleep(SIMULATED_DB_DELAY)
    return {"id": item_id, "name": f"item-{item_id}", "generated_at": time.time()}


@app.get("/api/data/{item_id}")
async def get_data(item_id: int, response: Response):
    key = f"data:{item_id}"
    response.headers["X-Served-By"] = HOSTNAME

    # 1. Check Redis (shared across all replicas).
    try:
        cached = await cache.get(key)
    except RedisError as exc:
        # Fail open: serve from the source of truth instead of returning 500.
        log.warning("redis read failed: %s", exc)
        response.headers["X-Cache"] = "BYPASS"
        return await slow_db_query(item_id)

    if cached is not None:
        response.headers["X-Cache"] = "HIT"
        return json.loads(cached)

    # 2. Miss: do the slow work, then store with an explicit TTL.
    data = await slow_db_query(item_id)
    try:
        await cache.set(key, json.dumps(data), ex=CACHE_TTL_SECONDS)
    except RedisError as exc:
        log.warning("redis write failed: %s", exc)
    response.headers["X-Cache"] = "MISS"
    return data


def _burn_cpu(n: int) -> int:
    total = 0
    for i in range(n):
        total += i * i % 7
    return total


@app.get("/api/compute")
def compute(n: int = 2_000_000):
    """Deliberately uncached, CPU-bound route used to drive auto-scaling."""
    n = max(1, min(n, 10_000_000))
    return {"n": n, "result": _burn_cpu(n), "served_by": HOSTNAME}


@app.get("/healthz")
async def healthz():
    try:
        await cache.ping()
    except RedisError:
        return Response(status_code=503, content="redis unavailable")
    return {"status": "ok", "host": HOSTNAME}
