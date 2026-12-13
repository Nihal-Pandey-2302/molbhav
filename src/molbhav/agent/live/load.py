"""FA15: run N live sessions at once and report what interfered. Each session is its own
worker process with its own folder, database, usage log and spend ledger; this script starts them
together, waits, and checks the things that could cross over: events naming another session's
threads, shared files, per-turn latency (p50/p95 per session and overall), SIE lock waits.

    molbhav live load --n 5 --root DIR --out report.json [--request req.json] [--timeout 600]
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from statistics import median

DEFAULT_REQUEST = {
    "item": {"sku": "TMT-12-FE500D"}, "qty": 2, "unit": "tonne", "need_by": "2026-12-18",
    "site": "Hadapsar site", "limits": {"target": 64200, "walk_away": 68800},
    "suppliers": {"S01": "sim", "S02": "sim", "S04": "sim"},
    "settings": {"approve": "auto-deny", "sim": "scripted", "inbound_screen": False},
}


def _pct(xs: list[float], q: float) -> float | None:
    if not xs:
        return None
    s = sorted(xs)
    return round(s[min(len(s) - 1, int(q * len(s)))], 2)


def inspect(root: Path, run_id: str) -> dict:
    """What one finished session looks like, and anything in it that belongs to another."""
    from molbhav.store import Store

    d = root / run_id
    s = Store(d / "run.db", run_id, live=True)
    sess, ev = s.session() or {}, s.events_since(0)
    s.close()
    turns = [e["body"]["turn_s"] for e in ev if e["kind"] == "timings" and "turn_s" in e["body"]]
    text_turns = [e["body"]["turn_s"] for e in ev if e["kind"] == "timings"
                  and e["body"].get("kind") == "text" and "turn_s" in e["body"]]
    foreign = [e["id"] for e in ev if e["thread_id"] and not e["thread_id"].startswith(run_id)]
    usage = []
    try:
        usage = [json.loads(line) for line in (d / "sie_usage.jsonl").read_text().splitlines() if line]
    except OSError:
        pass
    other_run = [u for u in usage if u.get("run_id") not in (None, run_id)]
    waits = [u["lock_wait_s"] for u in usage if u.get("lock_wait_s") is not None]
    po = None
    try:
        po = json.loads((d / "summary.json").read_text()).get("po")
    except (OSError, ValueError):
        pass
    return {"run_id": run_id, "status": sess.get("status"), "error": sess.get("error"),
            "events": len(ev), "turns": len(turns), "turn_p50": _pct(turns, 0.5),
            "turn_p95": _pct(turns, 0.95), "turn_max": round(max(turns), 2) if turns else None,
            "text_turn_median": round(median(text_turns), 2) if text_turns else None,
            "foreign_thread_events": foreign, "usage_lines_from_other_runs": len(other_run),
            "max_lock_wait_s": round(max(waits), 2) if waits else 0.0,
            "po_supplier": (po or {}).get("supplier_id"),
            "wall_s": sess.get("elapsed_s")}


def run(n: int, root: Path, out: Path, request: dict | None = None, timeout_s: float = 600,
        settings: dict | None = None) -> dict:
    from molbhav.agent.live import start

    req = json.loads(json.dumps(request or DEFAULT_REQUEST))
    req["settings"] = {**req.get("settings", {}), **(settings or {})}
    root.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%H%M%S")
    t0 = time.time()
    ids = [start(req, root, f"live-load{stamp}-{i}") for i in range(n)]  # detached workers, all at once
    from molbhav.store import Store

    done: dict[str, str] = {}
    while time.time() - t0 < timeout_s and len(done) < n:
        time.sleep(2)
        for rid in ids:
            if rid in done:
                continue
            st = Store(root / rid / "run.db", rid, live=True)
            sess = st.session() or {}
            st.close()
            if sess.get("status") in ("done", "stopped", "error"):
                done[rid] = sess["status"]
    rows = [inspect(root, rid) for rid in ids]
    allturns = []
    for rid in ids:
        from molbhav.store import Store as S2

        s = S2(root / rid / "run.db", rid, live=True)
        allturns += [e["body"]["turn_s"] for e in s.events_since(0)
                     if e["kind"] == "timings" and "turn_s" in e["body"]]
        s.close()
    rep = {"n": n, "wall_s": round(time.time() - t0, 1), "finished": len(done),
           "timed_out": [r for r in ids if r not in done],
           "statuses": {r["run_id"]: r["status"] for r in rows},
           "turns": len(allturns), "turn_p50": _pct(allturns, 0.5), "turn_p95": _pct(allturns, 0.95),
           "turn_max": round(max(allturns), 2) if allturns else None,
           "interference": {"foreign_thread_events": sum(len(r["foreign_thread_events"]) for r in rows),
                            "usage_lines_from_other_runs": sum(r["usage_lines_from_other_runs"] for r in rows)},
           "max_lock_wait_s": max((r["max_lock_wait_s"] for r in rows), default=0),
           "sessions": rows, "settings": req["settings"], "request": req}
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(rep, indent=2, ensure_ascii=False))
    return rep
