import json
import sqlite3
import threading
import time

from molbhav.agent import history
from molbhav.agent.live import start
from molbhav.store import Store
from molbhav.ui import data

# the stub supplier only talks about TMT-12, so the two lines are the same item in two quantities;
# the real two-item run (steel + cement) is in the evidence notes of FA12
REQ = {"items": [{"sku": "TMT-12-FE500D", "qty": 2, "unit": "tonne",
                  "limits": {"target": 64200, "walk_away": 68800}},
                 {"sku": "TMT-12-FE500D", "qty": 3, "unit": "tonne",
                  "limits": {"target": 64200, "walk_away": 68800}}],
       "need_by": "2026-12-18", "site": "Hadapsar site", "suppliers": {"S01": "sim", "S04": "sim"},
       "settings": {"engine": "stub", "basket": True, "approve": "ask", "approval_timeout_s": 60}}


def _decide(root, rid, decision, seen):
    p = root / rid / "run.db"
    for _ in range(400):
        time.sleep(0.1)
        if not p.exists():
            continue
        s = Store(p, rid, live=True)
        ev = [e for e in s.events_since(0) if e["kind"] == "approval_needed"]
        s.close()
        if ev:
            c = sqlite3.connect(str(p))
            for e in ev:
                data.decide(c, rid, e["body"]["po"]["po_id"], "po", decision, "t")
                seen.append(e["body"])
            c.close()
            return


def _run(tmp_path, monkeypatch, decision, rid):
    monkeypatch.setenv("MOLBHAV_LIVE_DIR", str(tmp_path))
    seen: list = []
    t = threading.Thread(target=_decide, args=(tmp_path, rid, decision, seen))
    t.start()
    start(REQ, tmp_path, rid, foreground=True)
    t.join()
    s = Store(tmp_path / rid / "run.db", rid, live=True)
    ev, sess = s.events_since(0), s.session()
    s.close()
    return ev, sess, seen, json.loads((tmp_path / rid / "summary.json").read_text())


def test_a_basket_gets_one_order_per_supplier_with_every_item_priced(tmp_path, monkeypatch):
    ev, sess, seen, summ = _run(tmp_path, monkeypatch, "approve", "b1")
    assert sess["status"] == "done" and len(summ["items"]) == 2
    assert all(i["status"] == "done" for i in summ["items"])
    # one card per chosen supplier, lines summed in code
    sids = [b["po"]["supplier_id"] for b in seen]
    assert len(sids) == len(set(sids)) and seen
    for b in seen:
        assert abs(b["po"]["total"] - sum(ln["landed_total"] for ln in b["po"]["lines"])) < 0.01
    assert sum(len(b["po"]["lines"]) for b in seen) == 2 and sorted(
        ln["qty"] for b in seen for ln in b["po"]["lines"]) == [2.0, 3.0]
    # the children's accepts were released and the history has both items
    sent = [e for e in ev if e["kind"] == "message_out" and e["body"]["purpose"] == "accept"
            and e["body"]["status"] == "sent"]
    assert {e["body"]["thread_id"].rsplit("-S", 1)[0] for e in sent} and len(sent) == 2
    rows = history.list_purchases(10)
    assert sorted(r["qty"] for r in rows if r["status"] == "approved") == [2.0, 3.0]
    assert all(e["thread_id"].startswith("b1") for e in ev if e["thread_id"])
    assert {e["body"].get("item") for e in ev if e["kind"] == "quote"} == {"TMT-12-FE500D"}


def test_rejecting_a_basket_order_buys_nothing(tmp_path, monkeypatch):
    ev, sess, _seen, summ = _run(tmp_path, monkeypatch, "reject", "b2")
    assert sess["status"] == "done" and history.list_purchases(10) == []
    assert not [e for e in ev if e["kind"] == "message_out" and e["body"]["purpose"] == "accept"
                and e["body"]["status"] == "sent"]
    assert all(o["decision"] == "reject" for o in summ["orders"])


def _wait_events(root, rid, pred, n=300):
    p = root / rid / "run.db"
    for _ in range(n):
        time.sleep(0.1)
        if not p.exists():
            continue
        s = Store(p, rid, live=True)
        ev = [e for e in s.events_since(0) if pred(e)]
        s.close()
        if ev:
            return ev
    return []


def test_a_person_can_play_a_supplier_in_a_basket(tmp_path, monkeypatch):
    """FA12c: the person's reply on the basket's page reaches the item thread it was for."""
    monkeypatch.setenv("MOLBHAV_LIVE_DIR", str(tmp_path))
    rid = "b3"
    req = {**REQ, "suppliers": {"S01": "sim", "S04": "human"},
           "settings": {**REQ["settings"], "answer_wait_s": 3}}
    seen: list = []

    def person():
        ev = _wait_events(tmp_path, rid, lambda e: e["kind"] == "message_out" and e["supplier_id"] == "S04")
        if not ev:
            return
        s = Store(tmp_path / rid / "run.db", rid, live=True)
        tid = ev[0]["thread_id"]  # an item thread of the basket
        s.db.execute("insert into human_inbound(run_id, thread_id, text, ts, kind) values(?,?,?,?,?)",
                     (rid, tid, "12 sutta saria 59000 per tonne, GST alag, freight included", "t", "text"))
        s.db.commit()
        s.close()
        seen.append(tid)

    t = threading.Thread(target=person)
    t.start()
    t2 = threading.Thread(target=_decide, args=(tmp_path, rid, "approve", []))
    t2.start()
    start(req, tmp_path, rid, foreground=True)
    t.join()
    t2.join()
    s = Store(tmp_path / rid / "run.db", rid, live=True)
    ev = s.events_since(0)
    s.close()
    assert seen and any(e["kind"] == "message_in" and e["thread_id"] == seen[0] for e in ev)


def test_owner_actions_and_hold_questions_reach_the_item_sessions(tmp_path, monkeypatch):
    """FA12c: the owner stops a supplier on the basket; the stop lands in the item thread and shows in the basket's events."""
    monkeypatch.setenv("MOLBHAV_LIVE_DIR", str(tmp_path))
    rid = "b4"

    def owner():
        if not _wait_events(tmp_path, rid, lambda e: e["kind"] == "message_out" and e["supplier_id"] == "S04"):
            return
        s = Store(tmp_path / rid / "run.db", rid, live=True)
        s.db.execute("insert into owner_actions(ts, kind, supplier_id, body) values(?,?,?,?)",
                     ("t", "stop_thread", "S04", "{}"))
        s.db.commit()
        s.close()

    t = threading.Thread(target=owner)
    t.start()
    t2 = threading.Thread(target=_decide, args=(tmp_path, rid, "approve", []))
    t2.start()
    start(REQ, tmp_path, rid, foreground=True)
    t.join()
    t2.join()
    s = Store(tmp_path / rid / "run.db", rid, live=True)
    ev = s.events_since(0)
    act = s.db.execute("select result from owner_actions").fetchall()
    s.close()
    assert any(e["kind"] == "thread_stopped" and e["supplier_id"] == "S04" for e in ev)
    assert act and "passed to" in act[0][0]


def test_a_hold_question_of_an_item_session_is_asked_on_the_basket_and_the_answer_goes_down(tmp_path):
    """FA12c: the owner answers once, on the basket; the item session reads it from its own store."""
    from types import SimpleNamespace

    from molbhav.agent.live.basket import BasketSession

    b = BasketSession(tmp_path / "bk", REQ)
    cdir = tmp_path / "bk" / "items" / "bk-i1"
    cdir.mkdir(parents=True)
    cs = Store(cdir / "run.db", "bk-i1", live=True)
    cq = cs.ask_owner("hold_decision", "advance 100% exceeds the owner's 30% maximum", {"facts": {"rule": "max_advance"}})
    cs.emit("owner_question", "bk-i1-S04", "S04", str(cq),
            {"id": cq, "text": "advance 100% exceeds the owner's 30% maximum", "kind": "hold_decision",
             "facts": {"rule": "max_advance"}})
    cs.close()
    ch = {"n": 1, "sku": "TMT-12-FE500D", "dir": cdir, "run_id": "bk-i1", "seen": 0, "po": None,
          "session": SimpleNamespace(request={"suppliers": {"S04": "sim"}})}
    b.children = [ch]
    b._mirror()
    ev = [e for e in b.store.events_since(0) if e["kind"] == "owner_question"]
    assert len(ev) == 1 and ev[0]["body"]["item"] == "TMT-12-FE500D" and ev[0]["thread_id"] == "bk-i1-S04"
    pid = ev[0]["body"]["id"]
    assert b.store.owner_answer(pid) is None
    b.store.db.execute("update owner_questions set answer='drop' where id=?", (pid,))
    b.store.db.commit()
    b._forward_answers()
    cs = Store(cdir / "run.db", "bk-i1", live=True)
    assert cs.owner_answer(cq) == "drop"
    cs.close()


def _mk(tmp_path, rid="live-20261214-000000-bk01"):
    from molbhav.agent.live.basket import BasketSession

    d = tmp_path / rid
    d.mkdir(parents=True)
    (d / "request.json").write_text(json.dumps(REQ))
    return d, BasketSession(d, REQ, poll_s=0.05)


def test_a_basket_checkpoint_round_trips(tmp_path, monkeypatch):
    """FA31: the parent's mirror position, item orders, merged orders and decisions come back after a restart."""
    monkeypatch.setenv("MOLBHAV_LIVE_DIR", str(tmp_path))
    d, b = _mk(tmp_path)
    b._start_children()
    for c in b.children:
        c["session"].stop = True  # not run: only the structure is needed
    po = {"po_id": "p1", "supplier_id": "S01", "lines": [], "total": 10.0}
    b.children[0].update(seen=7, po=po)
    b.merged["S01"] = {"po": {**po, "po_id": "m1", "items": ["a"]}, "children": [b.children[0]]}
    b._checkpoint(True, {"S01": "approve"})
    b.store.close()
    from molbhav.agent.live.basket import BasketSession

    b2 = BasketSession(d, REQ, poll_s=0.05)
    assert b2.resumable()
    b2._start_children(resume=True)
    raised, decided = b2._restore()
    assert raised and decided == {"S01": "approve"}
    assert b2.children[0]["seen"] == 7 and b2.children[0]["po"]["po_id"] == "p1"
    assert b2.merged["S01"]["po"]["po_id"] == "m1" and b2.merged["S01"]["children"][0] is b2.children[0]
    assert b2.children[1]["seen"] == 0 and b2.children[1]["po"] is None


def test_a_fresh_basket_is_not_resumable(tmp_path):
    _d, b = _mk(tmp_path, "live-20261214-000000-bk02")
    assert not b.resumable()


def test_a_finished_item_is_not_restarted_on_resume(tmp_path, monkeypatch):
    monkeypatch.setenv("MOLBHAV_LIVE_DIR", str(tmp_path))
    d, b = _mk(tmp_path, "live-20261214-000000-bk03")
    cdir = d / "items" / f"{d.name}-i1"
    cdir.mkdir(parents=True)
    s = Store(cdir / "run.db", cdir.name, live=True)
    s.set_session(status="done")
    s.close()
    b._start_children(resume=True)
    assert b.children[0]["status"] == "done" and not b.children[0]["thread"].is_alive()
