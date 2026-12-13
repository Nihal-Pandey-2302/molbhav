"""FA28: kill -9 the worker in a given state, restart through resume_all, finish, and check nothing went out twice.
`uv run python dev/fa28/kill_run.py <state> [--engine stub|real]`, state = replies | midway | approval.
Writes dev/fa28/out-<state>.json (a record of what was checked)."""
import json
import os
import signal
import sys
import tempfile
import time
from pathlib import Path

from molbhav.agent.live import live_root, resume_all, start
from molbhav.store import Store

STATE = sys.argv[1] if len(sys.argv) > 1 else "approval"
ENGINE = sys.argv[sys.argv.index("--engine") + 1] if "--engine" in sys.argv else "stub"
REQ = {"item": {"sku": "TMT-12-FE500D"}, "qty": 2, "unit": "tonne", "need_by": "2026-12-18", "site": "Hadapsar site",
       "limits": {"target": 64200, "walk_away": 68800}, "suppliers": {"S01": "sim", "S04": "sim", "S02": "sim"},
       "settings": {"engine": ENGINE, "approve": "ask", "approval_timeout_s": 120, "run_s": 240,
                    "sim_delay_s": 0}}


def events(d):
    s = Store(d / "run.db", d.name, live=True)
    ev, sess = s.events_since(0), s.session()
    s.close()
    return ev, sess


def wait(d, pred, timeout=120):
    t = time.time()
    while time.time() - t < timeout:
        ev, sess = events(d)
        if pred(ev, sess):
            return ev, sess
        time.sleep(0.2)
    raise SystemExit(f"timed out waiting in state {STATE}")


def main():
    root = Path(tempfile.mkdtemp(prefix="fa28-"))
    os.environ["MOLBHAV_LIVE_DIR"] = str(root)
    rid = start(REQ, root, f"live-k-{STATE}")
    d = live_root(root) / rid
    if STATE == "replies":
        wait(d, lambda ev, s: any(e["kind"] == "message_out" for e in ev))
    elif STATE == "midway":  # two supplier replies handled, no order yet: the negotiation is in progress
        wait(d, lambda ev, s: sum(e["kind"] == "decision" for e in ev) >= 3
             and not any(e["kind"] == "approval_needed" for e in ev), 300)
    else:
        wait(d, lambda ev, s: any(e["kind"] == "approval_needed" for e in ev))
    time.sleep(0.6)  # let a checkpoint land
    pid = int((d / "worker.pid").read_text())
    os.kill(pid, signal.SIGKILL)
    time.sleep(0.5)
    ev0, _ = events(d)
    out0 = [e["ref"] for e in ev0 if e["kind"] == "message_out" and e["body"].get("status") == "sent"]
    resumed = resume_all(root)
    wait(d, lambda ev, s: any(e["kind"] == "resumed" for e in ev), 60)
    ev_, _ = wait(d, lambda ev, s: any(e["kind"] == "approval_needed" for e in ev)
                      or s.get("status") in ("done", "stopped", "error"), 240)
    po = next((e for e in ev_ if e["kind"] == "approval_needed"), None)
    if po:
        c = Store(d / "run.db", rid, live=True)
        c.db.execute("insert or replace into approvals values(?,?,?,?,?,?)",
                     (rid, po["body"]["po"]["po_id"], "po", "approve", "t", "owner"))
        c.db.commit()
        c.close()
    ev, sess = wait(d, lambda ev, s: s.get("status") in ("done", "stopped", "error"), 180)
    sent = [e["ref"] for e in ev if e["kind"] == "message_out" and e["body"].get("status") == "sent"]
    accepts = [e for e in ev if e["kind"] == "message_out" and e["body"].get("status") == "sent"
               and e["body"].get("purpose") == "accept"]
    rec = {"state": STATE, "engine": ENGINE, "killed_pid": pid, "resumed": resumed, "final_status": sess.get("status"),
           "sent_before_kill": len(out0), "sent_total": len(sent), "duplicate_sends": len(sent) - len(set(sent)),
           "accepts_sent": len(accepts), "resumed_event": next(e["body"] for e in ev if e["kind"] == "resumed"),
           "deal": bool((d / "summary.json").exists() and json.loads((d / "summary.json").read_text()).get("deal"))}
    Path(__file__).with_name(f"out-{STATE}-{ENGINE}.json").write_text(json.dumps(rec, indent=1))
    print(json.dumps(rec))
    ok = rec["duplicate_sends"] == 0 and rec["final_status"] == "done" and rec["deal"]
    raise SystemExit(0 if ok else 1)


if __name__ == "__main__":
    main()
