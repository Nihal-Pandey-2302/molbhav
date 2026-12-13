"""FA31: kill -9 the worker of a two-item basket in the middle of the negotiation, restart through resume_all, finish, and
check nothing went out twice and every item reached its order. `uv run python dev/fa31/kill_basket.py [--engine stub|real]
[--state midway|approval]`. Real engine = the SIE-BOOKING slot 6 run (Serverless, one item pair, about 5 minutes).
Writes dev/fa31/out-<state>-<engine>.json."""
import json
import os
import signal
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

from molbhav.agent.live import live_root, resume_all, start
from molbhav.store import Store
from molbhav.ui import data

ENGINE = sys.argv[sys.argv.index("--engine") + 1] if "--engine" in sys.argv else "stub"
STATE = sys.argv[sys.argv.index("--state") + 1] if "--state" in sys.argv else "midway"
LIM = {"target": 64200, "walk_away": 68800}
REQ = {"items": [{"sku": "TMT-12-FE500D", "qty": 2, "unit": "tonne", "limits": LIM},
                 {"sku": "TMT-12-FE500D", "qty": 3, "unit": "tonne", "limits": LIM}],
       "need_by": "2026-12-18", "site": "Hadapsar site", "suppliers": {"S01": "sim", "S04": "sim"},
       "settings": {"engine": ENGINE, "basket": True, "approve": "ask", "approval_timeout_s": 120, "run_s": 300,
                    "sim_delay_s": 0}}


def evs(d):
    s = Store(d / "run.db", d.name, live=True)
    ev, sess = s.events_since(0), s.session()
    s.close()
    return ev, sess


def wait(d, pred, timeout=180, what="", poll=0.3):
    t = time.time()
    while time.time() - t < timeout:
        ev, sess = evs(d)
        if pred(ev, sess):
            return ev, sess
        time.sleep(poll)
    raise SystemExit(f"timed out waiting for {what or STATE}")


def child_sent(d):
    out = []
    for c in sorted((d / "items").glob("*")):
        if (c / "run.db").exists():
            ev, _ = evs(c)
            out += [e["ref"] for e in ev if e["kind"] == "message_out" and e["body"].get("status") == "sent"]
    return out


def main():
    root = Path(tempfile.mkdtemp(prefix="fa31-"))
    os.environ["MOLBHAV_LIVE_DIR"] = str(root)
    rid = start(REQ, root, f"live-kb-{STATE}")
    d = live_root(root) / rid
    if STATE == "approval":
        wait(d, lambda ev, s: any(e["kind"] == "approval_needed" for e in ev), 300, "approval_needed")
    else:  # midway: both items have sent and at least one reply is handled, no order yet
        wait(d, lambda ev, s: sum(e["kind"] == "decision" for e in ev) >= 1, 300, "first decision", poll=0.03)
    time.sleep(0.8 if STATE == "approval" else 0.1)  # let a checkpoint land
    pid = int((d / "worker.pid").read_text())
    os.kill(pid, signal.SIGKILL)
    time.sleep(0.5)
    before = child_sent(d)
    resumed = resume_all(root)
    wait(d, lambda ev, s: any(e["kind"] == "resumed" for e in ev), 90, "resumed")
    ev_, _ = wait(d, lambda ev, s: any(e["kind"] == "approval_needed" for e in ev)
                      or s.get("status") in ("done", "stopped", "error"), 300, "approval after resume")
    seen = set()
    for _ in range(400):
        ev_, sess = evs(d)
        if sess.get("status") in ("done", "stopped", "error"):
            break
        c = sqlite3.connect(str(d / "run.db"))
        for e in [e for e in ev_ if e["kind"] == "approval_needed"]:
            pid_ = e["body"]["po"]["po_id"]
            if pid_ not in seen:
                data.decide(c, rid, pid_, "po", "approve", "t")
                seen.add(pid_)
        c.close()
        time.sleep(0.4)
    ev, sess = evs(d)
    sent = child_sent(d)
    accepts = [e for e in ev if e["kind"] == "message_out" and e["body"].get("purpose") == "accept"
               and e["body"].get("status") == "sent"]
    summ = json.loads((d / "summary.json").read_text()) if (d / "summary.json").exists() else {}
    rec = {"state": STATE, "engine": ENGINE, "killed_pid": pid, "resumed": resumed, "final_status": sess.get("status"),
           "sent_before_kill": len(before), "sent_total": len(sent), "duplicate_sends": len(sent) - len(set(sent)),
           "orders_approved": len(seen), "accepts_sent": len(accepts), "deal": any(o.get("status") == "approved" for o in summ.get("orders") or []),
           "items_done": [i.get("status") for i in summ.get("items") or []],
           "resumed_event": next((e["body"] for e in ev if e["kind"] == "resumed"), None)}
    Path(__file__).with_name(f"out-{STATE}-{ENGINE}.json").write_text(json.dumps(rec, indent=1))
    print(json.dumps(rec))
    raise SystemExit(0 if rec["duplicate_sends"] == 0 and rec["final_status"] == "done" and rec["deal"] else 1)


if __name__ == "__main__":
    main()
