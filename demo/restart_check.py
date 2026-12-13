"""Kill-and-restart, end to end: a live negotiation survives its worker and the console dying (agent FA28).

1. Start the console in a throwaway live dir and start one session from a recorded request.json.
2. Once enquiries are out and the session is mid-negotiation, SIGKILL its worker and stop the console.
3. Start the console again: it calls resume_all() and must say it resumed the session.
4. Watch the session carry on, then check that no message went out twice (same out_id, or the same text to the
   same supplier) and that it reaches a finished or owner-waiting state.

    uv run python demo/restart_check.py --request demo/out/rehearsal-2026-12-13/run11/<run>/request.json

Writes demo/rehearsals/restart-check-<date>.json. Real model calls (simulated suppliers), so it spends a little.
"""
from __future__ import annotations

import argparse
import json
import os
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.request
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = [sys.executable, "-m", "molbhav.cli"]


def api(base: str, path: str, body: dict | None = None) -> dict:
    req = urllib.request.Request(base + path, data=None if body is None else json.dumps(body).encode(),
                                 headers={"content-type": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read())


def console(env: dict, port: int, log: Path) -> subprocess.Popen:
    fx = Path(env["MOLBHAV_LIVE_DIR"]).parent / "f.db"
    if not fx.exists():
        subprocess.run([sys.executable, "-c", f"from molbhav.ui import fixture; fixture.build({str(fx)!r})"],
                       cwd=ROOT, env=env, check=True)
    p = subprocess.Popen([*PY, "ui", "serve", "--db", str(fx), "--run", "fixture-run", "--port", str(port)],
                         cwd=ROOT, env=env, stdout=log.open("a"), stderr=subprocess.STDOUT)
    for _ in range(120):
        try:
            api(f"http://127.0.0.1:{port}", "/api/runs")
            return p
        except OSError:
            time.sleep(0.5)
    raise SystemExit("console did not come up")


def snapshot(db: Path) -> dict:
    c = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=5)
    try:
        status = c.execute("select status, phase from sessions").fetchone()
        outs = c.execute("select out_id, status from outbound").fetchall()
        sent = c.execute("select msg_id, thread_id, body from messages where direction='out'").fetchall()
        kinds = [k for (k,) in c.execute("select kind from events order by id")]
    finally:
        c.close()
    texts = {}
    for mid, tid, body in sent:
        t = (json.loads(body).get("text") or "").strip()
        texts.setdefault((tid, t), []).append(mid)
    return {"status": status[0] if status else None, "phase": status[1] if status else None,
            "outbound": len(outs), "sent_msgs": len(sent),
            "dup_out_ids": len(outs) - len({o for o, _ in outs}),
            "dup_texts": [mids for (_tid, t), mids in texts.items() if t and len(mids) > 1],
            "events": len(kinds), "resumed_events": kinds.count("resumed")}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--request", required=True)
    ap.add_argument("--port", type=int, default=8879)
    ap.add_argument("--kill-after-out", type=int, default=4, help="kill once this many messages are out")
    ap.add_argument("--watch-s", type=int, default=240)
    a = ap.parse_args(argv)
    tmp = Path(tempfile.mkdtemp(prefix="molbhav-restart-"))
    live = tmp / "live"
    live.mkdir()
    env = {k: v for k, v in os.environ.items() if k != "MOLBHAV_NO_RESUME"} | {"MOLBHAV_LIVE_DIR": str(live)}
    log, steps, t0 = tmp / "console.log", [], time.time()
    say = lambda what, x=None: (steps.append([round(time.time() - t0, 1), what, x]), print(f"{time.time() - t0:6.1f}s {what} {x if x is not None else ''}"))
    base = f"http://127.0.0.1:{a.port}"
    request = json.loads(Path(a.request).read_text())
    request.pop("run_id", None)
    ok = False
    ui = console(env, a.port, log)
    try:
        rid = api(base, "/api/console/start", request)["run_id"]
        db = live / rid / "run.db"
        say("started", rid)
        before = None
        for _ in range(600):
            time.sleep(1)
            if db.exists():
                s = snapshot(db)
                if s["sent_msgs"] >= a.kill_after_out and s["status"] in ("running", "waiting_supplier"):
                    before = s
                    break
                if s["status"] in ("done", "stopped", "error"):
                    say("ended before the kill point", s)
                    return 1
        if not before:
            say("never reached the kill point")
            return 1
        pid = int((live / rid / "worker.pid").read_text().strip())
        os.kill(pid, signal.SIGKILL)
        say("worker killed (SIGKILL)", {"pid": pid, **before})
        ui.send_signal(signal.SIGTERM)
        ui.wait(timeout=10)
        say("console stopped")
        time.sleep(2)
        n0 = log.read_text().count("resumed ")
        ui = console(env, a.port, log)
        said = log.read_text()[len(log.read_text()) - 2000:] if log.exists() else ""
        resumed = api(base, "/api/runs").get("resumed") or []
        say("console restarted", {"resumed": resumed, "printed": log.read_text().count("resumed ") > n0})
        if rid not in resumed:
            say("NOT resumed", said[-400:])
            return 1
        end = None
        for _ in range(a.watch_s):
            time.sleep(1)
            s = snapshot(db)
            if s["status"] in ("done", "stopped", "error", "waiting_owner") and s["sent_msgs"] > before["sent_msgs"]:
                end = s
                break
        end = end or snapshot(db)
        say("after restart", end)
        ok = (end["sent_msgs"] > before["sent_msgs"] and end["dup_out_ids"] == 0 and not end["dup_texts"]
              and end["status"] != "error")
        say("result", "PASS" if ok else "FAIL")
        try:
            api(base, "/api/console/stop", {"run": rid})
        except OSError:
            pass
    finally:
        ui.send_signal(signal.SIGTERM)
        try:
            ui.wait(timeout=10)
        except subprocess.TimeoutExpired:
            ui.kill()
        out = ROOT / "demo" / "rehearsals" / f"restart-check-{date.today().isoformat()}.json"
        out.write_text(json.dumps({"request": Path(a.request).name, "live_dir": "throwaway, under /tmp", "steps": steps,
                                   "ok": ok}, indent=1, ensure_ascii=False, default=str))
        print(f"log: {out}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
