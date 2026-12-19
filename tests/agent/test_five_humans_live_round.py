"""Live round: five people play suppliers on one order at once (stub models)."""
import os
import re
import threading
import time
from datetime import UTC, datetime

from molbhav.agent.live import start
from molbhav.store import Store

SIDS = ["S01", "S02", "S03", "S04", "S05"]
REQ = {"item": {"sku": "TMT-12-FE500D"}, "qty": 2, "unit": "tonne", "need_by": "2026-12-18",
       "site": "Hadapsar site", "limits": {"target": 64200, "walk_away": 68800},
       "suppliers": dict.fromkeys(SIDS, "human"),
       "settings": {"engine": "stub", "approve": "auto-deny", "answer_wait_s": 4}}


# what each person types, in turn, to our messages: S01 and S04 come down after the counter, the others hold their price
SCRIPT = {"S01": [57.2, 54.0], "S02": [61.2, 61.2], "S03": [58.8, 58.8], "S04": [56.4, 54.2], "S05": [63.0, 63.0]}
RATES = {s: v[0] for s, v in SCRIPT.items()}  # the first headline rate each person typed


def _person(tmp, rid, sid, rates, done):
    sent = 0
    for _ in range(600):
        time.sleep(0.1)
        p = tmp / rid / "run.db"
        if not p.exists():
            continue
        s = Store(p, rid, live=True)
        outs = sum(e["kind"] == "message_out" and e["supplier_id"] == sid for e in s.events_since(0))
        if outs > sent and sent < len(rates):
            s.db.execute("insert into human_inbound(run_id, thread_id, text, ts, kind) values(?,?,?,?,?)",
                         (rid, f"{rid}-{sid}", f"Rs {rates[sent]:g}/kg, GST extra, freight included",
                          datetime.now(UTC).isoformat(), "text"))
            s.db.commit()
            sent += 1
            if sent == len(rates):
                done.append(sid)
                s.close()
                return
        s.close()


def test_five_people_on_one_order_no_cross_talk_one_po_limits_hold(tmp_path, monkeypatch):
    # the stub reads only simulated suppliers; people's typed text goes to the regex reader. The worker is a subprocess, so the
    # patch rides in on a sitecustomize on its PYTHONPATH.
    (tmp_path / "sc").mkdir()
    (tmp_path / "sc" / "sitecustomize.py").write_text(
        "from molbhav.negotiate import stubs\nfrom molbhav.negotiate.fixture_intake import FixtureIntake\n"
        "_o = stubs.StubIntake.extract\nstubs.StubIntake.extract = lambda self, m: _o(self, m) or FixtureIntake().extract(m)\n")
    monkeypatch.setenv("PYTHONPATH", f"{tmp_path / 'sc'}:" + os.environ.get("PYTHONPATH", ""))
    rid, done = "five1", []
    ts = [threading.Thread(target=_person, args=(tmp_path, rid, s, SCRIPT[s], done)) for s in SIDS]
    [t.start() for t in ts]
    start(REQ, tmp_path, rid, foreground=True)
    [t.join() for t in ts]
    s = Store(tmp_path / rid / "run.db", rid, live=True)
    ev = s.events_since(0)
    s.close()
    assert sorted(done) == SIDS
    # no cross-talk: a message goes out on its own supplier's thread; it names no other supplier and shows no limit; another
    # supplier's rate appears only as a competing quote already on record (rule 4), never before that quote exists
    names = {e["supplier_id"]: e["body"].get("supplier") for e in ev if e["kind"] == "message_out"}  # noqa: F841
    seen: dict[str, int] = {}
    for e in ev:
        if e["kind"] == "quote" and e["body"].get("rate"):
            seen.setdefault(f"{e['body']['rate']:g}", e["id"])
    for e in ev:
        if e["kind"] != "message_out":
            continue
        sid, text = e["supplier_id"], e["body"].get("text", "")
        assert e["thread_id"] == f"{rid}-{sid}"
        assert not re.search(r"64,?200|68,?800", text), text
        for o in SIDS:
            if o != sid:
                assert not re.search(rf"\b{o}\b", text), (sid, text)
                fig = f"{RATES[o]:g}"
                if re.search(rf"(?<![\d.]){re.escape(fig)}(?![\d.])", text):
                    assert seen.get(fig, 10**9) < e["id"], ("figure before its quote exists", sid, o, text)
    # each quote is filed against the thread of the person who typed it
    for e in ev:
        if e["kind"] == "quote" and e["supplier_id"] in RATES and e["body"].get("rate"):
            assert e["body"]["rate"] in SCRIPT[e["supplier_id"]], e
    # limits: nothing accepted above the walk-away; at most one order waits for the owner
    appr = [e for e in ev if e["kind"] == "approval_needed"]
    assert len(appr) <= 1
    for e in appr:
        assert e["body"].get("total") is None or e["body"]["total"] <= 68800 * 2 * 1.2
    assert sum(e["kind"] == "po_created" for e in ev) <= 1
    q = {e["supplier_id"] for e in ev if e["kind"] == "quote" and e["body"].get("rate")}
    assert q == set(SIDS), q  # every person was read, nobody dropped
    assert len(appr) == 1, [e["kind"] for e in ev]  # exactly one PO waits for approval
    line = appr[0]["body"]["po"]["lines"][0]
    assert line["landed_per_unit"] <= 68800 and appr[0]["body"]["po"]["supplier_id"] in ("S01", "S04")
    sv = [e for e in ev if e["kind"] == "savings"][-1]["body"]  # the savings figure agrees with the PO and has a trail
    assert sv["saved_inr"] is not None and float(sv["saved_inr"]) > 0 and sv["trail"]
