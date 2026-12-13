import sqlite3

from molbhav.agent import history
from molbhav.agent.live import start
from molbhav.contracts import PurchaseOrder
from molbhav.negotiate.state import Requirement, State, Thread

REQ = {"item": {"sku": "TMT-12-FE500D"}, "qty": 2, "unit": "tonne", "need_by": "2026-12-18",
       "limits": {"target": 64200, "walk_away": 68800}, "suppliers": {"S01": "sim", "S04": "sim"},
       "settings": {"engine": "stub", "approve": "auto-deny"}}


def _po(po_id, landed, status="approved", sid="S01"):
    return PurchaseOrder(po_id, sid, [{"sku": "TMT-12-FE500D", "qty": 2, "unit": "tonne",
                                       "rate": landed / 1.18, "landed_per_unit": landed,
                                       "trail": ["x"]}], landed * 2, 0.0, None, None, status)


def test_purchases_and_reference_price_survive_between_runs(tmp_path):
    db = tmp_path / "owner.db"
    st = State("r", "s", "2026-12-14", Requirement("TMT-12-FE500D", 2, "tonne"))
    st.threads["t"] = Thread("t", "S01")
    for i, p in enumerate((60000, 62000, 64000)):
        history.record_run(f"r{i}", st, _po(f"po{i}", p), db)
    history.record_run("r9", st, _po("po9", 99999, status="awaiting_approval"), db)  # not approved
    assert next(r["po_id"] for r in history.list_purchases(10, db)) == "po2"  # an undecided PO is not an order
    assert history.reference_price("TMT-12-FE500D", db) == 62000.0  # median of approved only
    assert history.reference_price("CEM-ACC-PPC", db) is None
    assert history.supplier_record("S01", db)["approved_orders"] == 3


def test_approved_purchases_become_past_orders_and_history_rows(tmp_path, monkeypatch):
    db = tmp_path / "owner.db"
    monkeypatch.setenv("MOLBHAV_OWNER_DB", str(db))
    st = State("r", "s", "2026-12-14", Requirement("TMT-12-FE500D", 2, "tonne"))
    history.record_run("r1", st, _po("po1", 61000, sid="S04"), db)
    rows = history.history_rows(db)
    assert rows and rows[0]["supplier_id"] == "S04" and rows[0]["lines"][0]["sku"] == "TMT-12-FE500D"
    from molbhav.agent.live.plan import build
    from molbhav.world.loaders import load_suppliers

    base = {s.supplier_id: s.past_orders for s in load_suppliers()}["S04"]
    plan = build(REQ, {"engine": "stub", "use_history": True}, "h1")
    assert plan.world.suppliers["S04"].past_orders == base + 1
    plan2 = build(REQ, {"engine": "stub", "use_history": False}, "h2")
    assert plan2.world.suppliers["S04"].past_orders == base


def test_a_finished_session_writes_the_owner_history(tmp_path, monkeypatch):
    monkeypatch.setenv("MOLBHAV_OWNER_DB", str(tmp_path / "owner.db"))
    start(REQ, tmp_path, "h3", foreground=True)
    assert history.list_purchases(10, tmp_path / "owner.db") == []  # undecided is not an order
    c = sqlite3.connect(str(tmp_path / "owner.db"))
    assert c.execute("select count(*) from quotes where run_id='h3'").fetchone()[0] >= 1


def test_live_reset_removes_sessions_and_owner_db(tmp_path, monkeypatch):
    import sqlite3

    from molbhav.agent import history
    from molbhav.agent.live import reset
    from molbhav.store import Store

    monkeypatch.setenv("MOLBHAV_LIVE_DIR", str(tmp_path))
    monkeypatch.delenv("MOLBHAV_OWNER_DB", raising=False)
    assert history.owner_db_path() == tmp_path / "owner.db"
    sqlite3.connect(str(tmp_path / "owner.db")).close()
    d = tmp_path / "live-1"
    d.mkdir()
    Store(d / "run.db", "live-1", live=True).set_session(status="done")
    (tmp_path / "keep.txt").write_text("x")
    assert reset(tmp_path, dry_run=True)["sessions"] == ["live-1"]
    assert d.exists()
    reset(tmp_path)
    assert not d.exists() and not (tmp_path / "owner.db").exists()
    assert (tmp_path / "keep.txt").exists()
    assert history.history_rows() == []


def test_buy_again_builds_a_request_from_a_past_purchase(tmp_path):
    import json

    from molbhav.agent import history

    db = tmp_path / "owner.db"
    c = history._db(db)
    c.execute("insert into purchases(po_id, run_id, ts, supplier_id, sku, qty, unit, rate, landed_per_unit, status, "
              "delivery_date) values('P1','r1','2026-12-01T10:00:00+00:00','S01','TMT-12-FE500D',2,'tonne',56000,"
              "63000,'approved','2026-12-08')")
    c.execute("insert into quotes(run_id, ts, supplier_id, sku, rate) values('r1','t','S01','TMT-12-FE500D',56000)")
    c.execute("insert into quotes(run_id, ts, supplier_id, sku, rate) values('r1','t','S04','TMT-12-FE500D',57000)")
    c.commit()
    c.close()
    (tmp_path / "r1").mkdir()
    (tmp_path / "r1" / "request.json").write_text(json.dumps({"site": "Hadapsar site", "suppliers": {"S01": "sim"}}))
    r = history.buy_again("P1", db, today="2026-12-14")
    assert r["item"] == {"sku": "TMT-12-FE500D"} and r["qty"] == 2 and r["unit"] == "tonne"
    assert r["site"] == "Hadapsar site" and set(r["suppliers"]) == {"S01", "S04"}
    assert r["need_by"] == "2026-12-21" and r["limits"]["target"] <= 63000 and r["limits"]["walk_away"] > 0
    assert history.buy_again("nope", db) is None
