"""Measure restart-to-ready time of the SIE container and whether the first model load after a
restart ever hangs (seen once: the server became ready, the first bge-m3 load started in the same
second, and the server then sat idle at ~0% CPU for 8 minutes, answering nothing, until Docker
marked it unhealthy).

For each trial: `docker restart`, wait until /v1/models answers, wait `settle` seconds, then send a
small bge-m3 encode and time it. A trial fails if the models endpoint or the encode does not answer
within the timeout. Writes bench/results/sie-restart-<date>.json.
Run: uv run python -m molbhav.sie.restart_check [trials_per_setting] [settle_s ...]
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
from datetime import date
from pathlib import Path

import httpx

from molbhav.sie.client import exclusive

URL = "http://localhost:8080"
CONTAINER = "precedent-sie"


def trial(settle: float, ready_to: float = 90.0, call_to: float = 150.0) -> dict:
    t0 = time.time()
    subprocess.run(["docker", "restart", CONTAINER], check=True, capture_output=True, timeout=120)
    rec: dict = {"settle_s": settle}
    while time.time() - t0 < ready_to:
        try:
            httpx.get(f"{URL}/v1/models", timeout=3).raise_for_status()
            rec["ready_s"] = round(time.time() - t0, 1)
            break
        except (httpx.HTTPError, OSError):
            time.sleep(0.5)
    else:
        return {**rec, "ok": False, "failed": f"models endpoint not ready in {ready_to:.0f}s"}
    time.sleep(settle)
    t1 = time.time()
    while True:  # 503 MODEL_LOADING is normal while the model loads: retry until 200 or the timeout
        try:
            r = httpx.post(
                f"{URL}/v1/encode/BAAI/bge-m3", json={"items": [{"text": "x"}]}, timeout=10
            )
        except httpx.HTTPError as e:
            r, err = None, type(e).__name__
        if r is not None and r.status_code == 200:
            rec.update(first_call_s=round(time.time() - t1, 1), ok=True)
            return rec
        if time.time() - t1 > call_to:
            code = f"HTTP {r.status_code}" if r is not None else err
            return {
                **rec,
                "ok": False,
                "failed": f"no 200 from the first encode in {call_to:.0f}s (last: {code})",
            }
        time.sleep(1)


def main(argv: list[str]) -> None:
    n = int(argv[0]) if argv else 5
    settles = [float(x) for x in argv[1:]] or [0.0, 5.0]
    rows = []
    for s in settles:
        for _ in range(n):
            with exclusive():  # other clients wait; no call is in flight during the restart
                rows.append(trial(s))
    p = Path(f"bench/results/sie-restart-{date.today().isoformat()}.json")
    p.write_text(json.dumps(rows, indent=1))
    for s in settles:
        sel = [r for r in rows if r["settle_s"] == s]
        ready = [r["ready_s"] for r in sel if "ready_s" in r]
        print(f"settle {s}s: ok {sum(r['ok'] for r in sel)}/{len(sel)}; ready_s {ready}; "
              f"first_call_s {[r.get('first_call_s') for r in sel]}")  # fmt: skip
    print("->", p)


if __name__ == "__main__":
    main(sys.argv[1:])
