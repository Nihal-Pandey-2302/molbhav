"""coord 2026-12-15 19:05: the short re-take passes only when the order the owner approved is the phone supplier's."""
import importlib.util
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _mod():
    sys.path.insert(0, str(ROOT / "demo"))
    spec = importlib.util.spec_from_file_location("rehearse", ROOT / "demo/rehearse.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _run(tmp_path, approved_sup, sent):
    c = sqlite3.connect(tmp_path / "run.db")
    c.execute("create table events(id integer primary key, kind text, body text)")
    c.execute("create table approvals(run_id text, ref text, kind text, decision text, ts text, by text)")
    for po, sup in (("po1", "S04"), ("po2", "S02")):
        c.execute("insert into events(kind, body) values('approval_needed', ?)", (json.dumps({"po": {"po_id": po, "supplier_id": sup}}),))
    c.execute("insert into approvals values('r', ?, 'po', 'approve', 't', 'human')", ({"S04": "po1", "S02": "po2"}[approved_sup],))
    for sup, po in sent:
        c.execute("insert into events(kind, body) values('message_out', ?)", (json.dumps(
            {"purpose": "accept", "sent": True, "status": "sent", "supplier_id": sup, "po_id": po, "rate": 69000}),))
    c.execute("insert into events(kind, body) values('message_out', ?)", (json.dumps(
        {"purpose": "accept", "sent": False, "status": "awaiting_approval", "supplier_id": "S04"}),))  # held: not counted
    c.commit()
    c.close()
    return tmp_path


def test_retake_passes_only_for_the_phone_suppliers_order(tmp_path):
    m = _mod()
    assert m.retake_check(_run(tmp_path / "a", "S02", [("S02", "po2")]) if (tmp_path / "a").mkdir() is None else None, "S02")["ok"]
    (tmp_path / "b").mkdir()
    bad = m.retake_check(_run(tmp_path / "b", "S04", [("S04", "po1")]), "S02")  # the 15 Dec rehearsal's outcome
    assert not bad["ok"] and bad["approved"] == [("po1", "S04", None)]
    (tmp_path / "c").mkdir()
    assert not m.retake_check(_run(tmp_path / "c", "S02", [("S02", "po2"), ("S04", "po1")]), "S02")["ok"]  # two accepts out


def test_retake_flag_skips_the_other_beats_and_implies_the_basket():
    src = (ROOT / "demo/rehearse.py").read_text()
    assert '"--retake"' in src and "a.basket = a.basket or a.retake" in src
    assert src.count("if not a.retake:") >= 4 and "window.RETAKE" in src and "/^Leave/" in src
