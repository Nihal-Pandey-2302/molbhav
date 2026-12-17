import json
import sqlite3

from molbhav.eval.po_accept_app import check_basket

CARD = {"po_id": "r-po-S02", "lines": [{"sku": "TMT", "qty": 2.0, "supplier_rate": 54000, "landed_per_unit": 63496.98}]}


def _db(path, rows, outbound=(), approvals=()):
    path.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(path)
    c.executescript(
        "create table events(id integer primary key, kind, ref, body);"
        "create table approvals(kind, decision, ref, ts);create table outbound(out_id, status);"
    )
    for k, ref, b in rows:
        c.execute("insert into events(kind,ref,body) values(?,?,?)", (k, ref, json.dumps(b)))
    c.executemany("insert into outbound values(?,?)", outbound)
    c.executemany("insert into approvals values('po',?,?,1)", approvals)
    c.commit()
    c.close()


def _basket(tmp, rate, with_accept=True):
    run = tmp / "r"
    _db(run / "run.db", [("approval_needed", "r-po-S02", {"po": CARD})], approvals=[("approve", "r-po-S02")])
    ipo = {"po_id": "r-i1-po1", "lines": CARD["lines"]}
    acc = {"purpose": "accept", "status": "sent", "out_id": "o1", "po_id": "r-i1-po1", "rate": rate, "qty": 2.0, "landed_per_unit": 63496.98}
    _db(run / "items/r-i1/run.db",
        [("approval_needed", "r-i1-po1", {"po": ipo})] + [("message_out", None, {"purpose": "accept", "out_id": "o1", "status": "awaiting_approval"})]
        + ([("message_out", None, acc)] if with_accept else []),
        outbound=[("o1", "sent")])
    return run / "run.db"


def test_basket_ok(tmp_path):
    st, pr, _ = check_basket(_basket(tmp_path, 54000.0))
    assert (st, pr) == ("basket_checked", [])


def test_basket_wrong_rate_and_missing_accept(tmp_path):
    _, pr, _ = check_basket(_basket(tmp_path / "a", 53000.0))
    assert any("rate sent 53000.0" in x for x in pr)
    _, pr, _ = check_basket(_basket(tmp_path / "b", 54000.0, with_accept=False))
    assert any("has no accept sent" in x for x in pr)


def test_not_a_basket(tmp_path):
    _db(tmp_path / "run.db", [])
    assert check_basket(tmp_path / "run.db")[0] == "not_basket"
