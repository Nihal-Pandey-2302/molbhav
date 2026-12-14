"""rehearse.py checks the storyboard request against agent's golden fields before filming (14 Dec: a parser
regression dropped the quantity and the rehearsal sat 13 minutes before anyone saw it)."""
import json
import importlib.util
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("rehearse", ROOT / "demo/rehearse.py")
R = importlib.util.module_from_spec(spec)
spec.loader.exec_module(R)
MON = date(2026, 12, 14)
CANDS = [{"sku": s} for s in ("TMT-12-FE500D", "TMT-12-FE550D", "TMT-12-FE500")]


def test_the_storyboard_request_passes_with_candidates_or_the_grade():
    f = {"item": None, "qty": 2.0, "unit": "tonne", "need_by": "2026-12-18", "site": "Hadapsar site"}
    assert R.golden(f, CANDS, MON) == []
    assert R.golden(f | {"item": {"sku": "TMT-12-FE500D"}}, [], MON) == []


def test_a_dropped_quantity_or_wrong_friday_fails_at_once():
    f = {"item": None, "qty": None, "unit": None, "need_by": "2026-12-24", "site": "Hadapsar site"}
    bad = R.golden(f, CANDS, MON)
    assert any(b.startswith("qty None") for b in bad) and any("2026-12-18" in b for b in bad)
    assert R.golden(f | {"qty": 2.0, "unit": "tonne", "need_by": "2026-12-18"}, CANDS[:1], MON)  # one grade only


def test_basket_money_needs_a_stamped_accept_at_the_orders_and_the_approved_rate(tmp_path):
    """FA54 (coord and sie): approving the merged card must release each item's accept at the rate the owner saw."""
    import sqlite3

    def child(name, accepts, po_rate=58600):
        d = tmp_path / "run" / "items" / name
        d.mkdir(parents=True)
        c = sqlite3.connect(d / "run.db")
        c.execute("create table events(id integer primary key, ts text, kind text, thread_id text, supplier_id text, "
                  "ref text, body text)")
        po = {"po_id": f"{name}-po2", "supplier_id": "S02",
              "lines": [{"sku": "TMT-12", "supplier_rate": po_rate, "rate_unit": "tonne", "landed_per_unit": 1.0}]}
        c.execute("insert into events(kind, ref, body) values('approval_needed', ?, ?)", (po["po_id"], json.dumps({"po": po})))
        for m in accepts:
            c.execute("insert into events(kind, body) values('message_out', ?)", (json.dumps(m),))
        c.commit(); c.close()

    child("i1", [{"purpose": "accept", "sent": True, "po_id": "i1-po2", "rate": 58600}])
    rows = R.basket_money(tmp_path / "run", {"TMT-12": 58600})
    assert [r["ok"] for r in rows] == [True]
    assert not R.basket_money(tmp_path / "run", {"TMT-12": 58950})[0]["ok"]  # the card said another rate
    child("i2", [{"purpose": "accept", "sent": True, "rate": 58600}])  # an accept with no order stamp
    rows = {r["item"]: r for r in R.basket_money(tmp_path / "run", {"TMT-12": 58600})}
    assert rows["i1"]["ok"] and not rows["i2"]["ok"] and rows["i2"]["why"] == "accept not stamped with its order"
    child("i3", [{"purpose": "counter", "sent": True}])
    assert R.basket_money(tmp_path / "run", {"TMT-12": 58600})[-1]["why"] == "no accept was sent"
    # FA55: an item the merged card left out ('missing') sends nothing, and that is right; sending for it is wrong
    (tmp_path / "run" / "items" / "i3" / "request.json").write_text(json.dumps({"item": {"sku": "CEM-53"}}))
    assert R.basket_money(tmp_path / "run", {"TMT-12": 58600})[-1] == {
        "item": "i3", "sku": "CEM-53", "ok": True, "why": "not on the approved card; nothing sent"}
    child("i4", [{"purpose": "accept", "sent": True, "po_id": "i4-po2", "rate": 58600}])
    (tmp_path / "run" / "items" / "i4" / "request.json").write_text(json.dumps({"item": {"sku": "CEM-53"}}))
    assert R.basket_money(tmp_path / "run", {"TMT-12": 58600})[-1]["why"] == "an accept went out for an item not on the approved card"
