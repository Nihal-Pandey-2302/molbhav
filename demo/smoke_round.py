"""Smoke check, run 1: the judges' round as the final runs it, owner side and one judge phone, against a running
`demo/final_day.py --public --no-funnel`.

1. Starts a fresh request on the console with the day's settings (final_day's: the stage timebox on) and the finals cast,
   one supplier played by a person (S01), the rest simulated.
2. One judge phone (demo/smoke_judge.py) claims that supplier through the guard and plays the card's three moves.
3. /stage is shot every 10 s at 1920x1080 (the round countdown must show).
4. Once the judge phone is done and the order card waits for approval, the owner approves it as shown; the run is
   followed to its end.
5. Writes demo/out/smoke-<date>/round.json: timings, the approval, the judge's record, and the spend since the start
   (frontier from bench/spend.jsonl and the live dir's spend.jsonl files, SIE from bench/sie_usage.jsonl). Stops the
   session if the spend passes --stop-usd.

    uv run python demo/smoke_round.py --console http://127.0.0.1:8765 --guard http://127.0.0.1:8780 --token <code> \
        --live-dir ~/.cache/molbhav/live-<date>
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "demo"))
import smoke_judge

ME = "S01"
LIMITS = {"target": 64200, "walk_away": 68800}  # the finals storyboard's limits


def api(base: str, path: str, body: dict | None = None) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(base + path, data, {"Content-Type": "application/json"} if data else {},
                                 method="POST" if data else "GET")
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read() or b"{}")


def _ts(s: str | None) -> float:
    try:
        return datetime.fromisoformat(str(s)).timestamp()
    except (TypeError, ValueError):
        return 0.0


def spend_since(t0: float, live: Path) -> dict:
    """Frontier dollars (bench ledger + the session ledgers under the live dir) and SIE dollars since t0."""
    llm, sie, seen = 0.0, 0.0, set()
    for f in [ROOT / "bench/spend.jsonl", *sorted(live.glob("**/spend.jsonl"))]:
        for ln in f.read_text().splitlines() if f.exists() else []:
            try:
                r = json.loads(ln)
            except ValueError:
                continue
            if _ts(r.get("ts")) < t0 or ln in seen:
                continue
            seen.add(ln)
            if r.get("stream") == "sie":
                continue  # counted from sie_usage below
            llm += float(r.get("usd") or 0)
    # a live session writes its SIE calls to its own folder, not to the bench log (smoke 2026-12-17)
    for f in [ROOT / "bench/sie_usage.jsonl", *sorted(live.glob("**/sie_usage.jsonl"))]:
        for ln in f.read_text().splitlines() if f.exists() else []:
            try:
                r = json.loads(ln)
            except ValueError:
                continue
            if _ts(r.get("ts")) >= t0 and ln not in seen:
                seen.add(ln)
                sie += float(r.get("est_cost_usd") or 0)
    return {"llm_usd": round(llm, 4), "sie_usd": round(sie, 5), "total_usd": round(llm + sie, 4)}


def shoot(url: str, path: Path) -> bool:
    chrome = shutil.which("google-chrome")
    if not chrome:
        return False
    r = subprocess.run(["nice", "-n", "10", chrome, "--headless=new", "--disable-gpu", "--hide-scrollbars",
                        "--window-size=1920,1080", "--virtual-time-budget=6000", f"--screenshot={path}", url],
                       capture_output=True, timeout=60, check=False)
    return r.returncode == 0 and path.exists()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--console", default="http://127.0.0.1:8765")
    ap.add_argument("--guard", default="http://127.0.0.1:8780")
    ap.add_argument("--token", required=True)
    ap.add_argument("--live-dir", required=True)
    ap.add_argument("--minutes", type=float, default=8.0, help="give up after this long")
    ap.add_argument("--stop-usd", type=float, default=1.0)
    ap.add_argument("--keep-at-approval", default="", help="copy the run folder here when the order card appears (a layout fixture)")
    ap.add_argument("--offline", action="store_true", help="checking this script: stub engine, scripted suppliers, no spend")
    ap.add_argument("--out", default=str(ROOT / "demo/out" / f"smoke-{date.today().isoformat()}"))
    a = ap.parse_args(argv)
    out, live = Path(a.out), Path(a.live_dir).expanduser()
    (out / "stage").mkdir(parents=True, exist_ok=True)
    rec: dict = {"t0": datetime.now().isoformat(timespec="seconds"), "events": []}
    t0 = time.time()

    def note(what: str, **kw):
        rec["events"].append({"t": round(time.time() - t0, 1), "what": what, **kw})
        print(f"[{time.time() - t0:6.1f}s] {what} {kw if kw else ''}")

    settings = api(a.console, "/api/console/settings")
    note("settings", stage_timebox_s=settings.get("stage_timebox_s"), stage_quiet_s=settings.get("stage_quiet_s"),
         engine=settings.get("engine"))
    cfg = api(a.console, "/api/console/config")
    cast = (cfg.get("cast") or {}).get("request") or {}
    req = {**cast, "need_by": cast.get("need_by"), "limits": LIMITS,
           "suppliers": {**(cast.get("suppliers") or {}), ME: "human"},
           "settings": {**settings, **(cast.get("settings") or {}),
                        **({"engine": "stub", "sim": "scripted", "sim_mix": 0.0} if a.offline else {})}}
    req["item"] = {"sku": cast["item"]["sku"], "name": next((c.get("name") for c in cfg.get("catalogue") or []
                                                             if c.get("sku") == cast["item"]["sku"]), cast["item"]["sku"])}
    run = api(a.console, "/api/console/start", req)["run_id"]
    note("started", run=run, suppliers=req["suppliers"])
    rec["run"] = run

    judge = {}
    jt = threading.Thread(target=lambda: judge.update(rc=smoke_judge.main(
        ["--guard", a.guard, "--token", a.token, "--run", run, "--out", str(out)])), daemon=True)
    time.sleep(3)
    jt.start()

    stage = f"{a.console}/stage?run={run}"
    last_shot, approved, n = 0.0, None, 0
    end = t0 + a.minutes * 60
    while time.time() < end:
        if time.time() - last_shot >= 10:
            n += 1
            shoot(stage, out / "stage" / f"stage-{n:03d}-t{int(time.time() - t0):03d}s.png")
            last_shot = time.time()
        ses = api(a.console, f"/api/console/session?run={run}")
        if ses.get("stage_closes_at") and "clock_started" not in {e["what"] for e in rec["events"]}:
            note("clock_started", stage_closes_at=ses.get("stage_closes_at"))
        sp = spend_since(t0, live)
        if sp["total_usd"] > a.stop_usd:
            note("STOP: spend over the limit", **sp)
            api(a.console, "/api/console/stop", {"run": run})
            break
        if approved is None and not jt.is_alive():  # the judge's moves first: approving ends the round
            v = api(a.console, f"/api/view?run={run}")
            card = next((i for i in v.get("inbox") or [] if i.get("kind") == "po" and i.get("status") == "awaiting_approval"
                         and not i.get("decision") and not i.get("superseded") and not i.get("blocked")), None)
            if card:
                note("order card", ref=card["ref"], supplier=(card.get("po") or {}).get("supplier_id"),
                     total=(card.get("po") or {}).get("total"))
                n += 1
                shoot(stage, out / "stage" / f"stage-{n:03d}-t{int(time.time() - t0):03d}s-approval.png")
                if a.keep_at_approval:
                    shutil.copytree(live / run, Path(a.keep_at_approval) / run, dirs_exist_ok=True)
                approved = api(a.console, "/api/decide", {"run": run, "ref": card["ref"], "kind": "po", "decision": "approve"})
                note("approved", result=approved)
        if ses.get("status") in ("done", "error", "stopped"):
            note("session ended", status=ses.get("status"), ended=ses.get("ended"))
            break
        time.sleep(3)
    else:
        note("gave up: time")
    n += 1
    shoot(stage, out / "stage" / f"stage-{n:03d}-t{int(time.time() - t0):03d}s-end.png")
    jt.join(timeout=120)
    rec["judge_rc"] = judge.get("rc")
    rec["spend"] = spend_since(t0, live)
    note("spend", **rec["spend"])
    (out / "round.json").write_text(json.dumps(rec, ensure_ascii=False, indent=2))
    print(f"saved {out / 'round.json'}")
    ok = bool(approved and approved.get("ok")) and judge.get("rc") == 0
    return 0 if ok else 2


if __name__ == "__main__":
    sys.exit(main())
