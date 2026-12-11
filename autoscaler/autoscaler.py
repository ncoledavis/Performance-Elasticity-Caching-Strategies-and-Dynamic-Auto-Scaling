#!/usr/bin/env python3
"""Target-tracking autoscaler for the Compose `app` service.

Mirrors the Kubernetes HPA algorithm:
    desired = ceil(current * avg_utilization / target)
Scale-up is quick (short cooldown). Scale-down uses a stabilization window:
the replica count only drops to the highest recommendation seen during the
window, which prevents flapping on brief dips.

Utilization = container CPU% / (CPU limit * 100), the same idea as an HPA
measuring usage against resources.requests.cpu.
"""
import argparse
import math
import subprocess
import time
from collections import deque


def run(cmd: list[str]) -> str:
    return subprocess.run(cmd, check=True, capture_output=True, text=True).stdout.strip()


def app_containers(service: str) -> list[str]:
    out = run(["docker", "compose", "ps", "-q", service])
    return [c for c in out.splitlines() if c]


def avg_utilization(ids: list[str], cpu_limit: float) -> float:
    out = run(["docker", "stats", "--no-stream", "--format", "{{.CPUPerc}}", *ids])
    vals = [float(line.strip().rstrip("%")) for line in out.splitlines() if line.strip()]
    if not vals:
        return 0.0
    return (sum(vals) / len(vals)) / (cpu_limit * 100) * 100


def scale(service: str, n: int) -> None:
    run(["docker", "compose", "up", "-d", "--no-recreate", "--no-build",
         "--scale", f"{service}={n}", service])


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--service", default="app")
    p.add_argument("--target", type=float, default=50.0, help="target CPU utilization %%")
    p.add_argument("--min", type=int, default=2, dest="min_r")
    p.add_argument("--max", type=int, default=6, dest="max_r")
    p.add_argument("--cpu-limit", type=float, default=0.5, help="must match compose cpus")
    p.add_argument("--interval", type=float, default=5, help="seconds between checks")
    p.add_argument("--up-cooldown", type=float, default=15)
    p.add_argument("--down-window", type=float, default=120, help="scale-down stabilization seconds")
    p.add_argument("--tolerance", type=float, default=0.10)
    a = p.parse_args()

    recs: deque[tuple[float, int]] = deque()  # (timestamp, desired replicas)
    last_up = 0.0
    print(f"autoscaler: target={a.target}% min={a.min_r} max={a.max_r} "
          f"up_cooldown={a.up_cooldown}s down_window={a.down_window}s", flush=True)

    while True:
        loop_start = time.time()
        try:
            ids = app_containers(a.service)
            current = len(ids)
            if current == 0:
                scale(a.service, a.min_r)
                time.sleep(a.interval)
                continue

            util = avg_utilization(ids, a.cpu_limit)
            ratio = util / a.target
            desired = current if abs(1 - ratio) <= a.tolerance else math.ceil(current * ratio)
            desired = max(a.min_r, min(a.max_r, desired))

            now = time.time()
            recs.append((now, desired))
            while recs and now - recs[0][0] > a.down_window:
                recs.popleft()

            action = "hold"
            if desired > current:
                if now - last_up >= a.up_cooldown:
                    scale(a.service, desired)
                    last_up = now
                    action = f"scale up -> {desired}"
                else:
                    action = "scale up pending (cooldown)"
            elif desired < current:
                stabilized = max(r for _, r in recs)
                if stabilized < current:
                    scale(a.service, stabilized)
                    action = f"scale down -> {stabilized}"
                else:
                    action = f"scale down held (window max={stabilized})"

            print(f"{time.strftime('%H:%M:%S')} replicas={current} cpu={util:5.1f}% "
                  f"desired={desired} {action}", flush=True)
        except subprocess.CalledProcessError as e:
            print(f"error: {e.stderr.strip() if e.stderr else e}", flush=True)

        time.sleep(max(0, a.interval - (time.time() - loop_start)))


if __name__ == "__main__":
    main()
