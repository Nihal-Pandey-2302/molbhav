from molbhav.agent import history, memory
from molbhav.agent.live import start
from molbhav.store import Store

REQ = {"item": {"sku": "TMT-12-FE500D"}, "qty": 2, "unit": "tonne", "need_by": "2026-12-18",
       "site": "Hadapsar site", "limits": {"target": 64200, "walk_away": 68800},
       "suppliers": {"S01": "sim", "S04": "sim"},
       "settings": {"engine": "stub", "approve": "auto-deny"}}


def _seed(db, sid="S01", sku="TMT-12-FE500D", drops=(0.03, 0.025, 0.02, 0.0, 0.03)):
    """Five past negotiations: round 0 at 70,000, round 1 a little lower, round 2 lower by `drop`."""
    c = history._db(db)
    with c:
        for i, d in enumerate(drops):
            r1 = 69000.0
            for rnd, landed in ((0, 70000.0), (1, r1), (2, round(r1 * (1 - d), 2))):
                c.execute("insert into rounds(run_id, ts, supplier_id, sku, round, landed, reply_s) "
                          "values(?,?,?,?,?,?,?)", (f"old{i}", "t", sid, sku, rnd, landed, 30.0 + i))
    c.close()


def test_the_profile_is_computed_in_code_from_past_rounds(tmp_path):
    db = tmp_path / "owner.db"
    _seed(db)
    p = memory.profile("S01", "TMT-12-FE500D", db)
    assert p["deals"] == 5 and p["median_reply_s"] == 32.0
    s = memory.second_counter(p)
    assert (s["n"], s["conceded"]) == (5, 4) and abs(s["lo"] - 0.02) < 1e-9 and abs(s["hi"] - 0.03) < 1e-9
    assert memory.reason_line(p) == "S01 conceded 2-3% on the second counter in 4 of 5 past deals"
    shift, why = memory.open_shift(p)
    assert abs(shift - 0.013125) < 1e-9 and why == memory.reason_line(p)  # half the mean (2.625%)
    assert memory.press_order({"S01": p, "S04": memory.profile("S04", None, db)})[0]["supplier_id"] == "S01"


def test_too_little_history_says_nothing(tmp_path):
    db = tmp_path / "owner.db"
    _seed(db, drops=(0.03, 0.03))
    p = memory.profile("S01", "TMT-12-FE500D", db)
    assert memory.second_counter(p) is None and memory.open_shift(p) == (0.0, None)


def _first_counter(tmp_path, monkeypatch, mode, rid):
    monkeypatch.setenv("MOLBHAV_LIVE_DIR", str(tmp_path / rid))
    _seed(tmp_path / rid / "owner.db")
    req = {**REQ, "settings": {**REQ["settings"], "supplier_memory": mode}}
    start(req, tmp_path / rid, rid, foreground=True)
    s = Store(tmp_path / rid / rid / "run.db", rid, live=True)
    ev = s.events_since(0)
    s.close()
    first = next(e for e in ev if e["kind"] == "decision" and e["supplier_id"] == "S01"
                 and e["body"]["action"] == "counter")
    return ev, first["body"]


def test_use_mode_opens_lower_and_records_the_reason(tmp_path, monkeypatch):
    ev0, d0 = _first_counter(tmp_path, monkeypatch, "show", "m0")
    ev1, d1 = _first_counter(tmp_path, monkeypatch, "use", "m1")
    land = lambda d: float(d["reason"].split("landed ")[2].split(" ")[0].replace(",", ""))
    assert land(d1) < land(d0) and "supplier_memory" in d1["rules"] and "supplier_memory" not in d0["rules"]
    assert "S01 conceded 2-3% on the second counter in 4 of 5 past deals" in d1["reason"]
    m = next(e for e in ev1 if e["kind"] == "supplier_memory")
    assert m["body"]["press_order"][0]["supplier_id"] == "S01" and "S01" in m["body"]["reasons"]
    assert any(e["kind"] == "supplier_memory" for e in ev0)  # show mode still shows


def test_a_finished_session_records_each_suppliers_rounds(tmp_path, monkeypatch):
    monkeypatch.setenv("MOLBHAV_LIVE_DIR", str(tmp_path))
    start(REQ, tmp_path, "m2", foreground=True)
    c = history._db(tmp_path / "owner.db")
    n = c.execute("select count(*) from rounds where run_id='m2'").fetchone()[0]
    c.close()
    assert n >= 2
