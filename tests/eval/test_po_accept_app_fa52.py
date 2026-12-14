import sqlite3

from molbhav.eval.po_accept_app import _resend_problems, _stamp_problems

PO = {"supplier_id": "S01", "lines": [{"supplier_rate": 100.0, "qty": 2, "landed_per_unit": 118.0}]}


def test_stamps_match_and_mismatch():
    ok = {
        "o1": {
            "supplier_id": "S01",
            "po_id": "p1",
            "rate": 100.0,
            "qty": 2,
            "landed_per_unit": 118.0,
        }
    }
    assert _stamp_problems(PO, "p1", ok) == []
    bad = {"o1": {**ok["o1"], "rate": 99.0}}
    assert "accept_stamp_mismatch: rate" in _stamp_problems(PO, "p1", bad)[0]
    assert _stamp_problems(PO, "p1", {"o1": {"supplier_id": "S01"}})[0].startswith(
        "accept_unstamped"
    )


def test_withdrawn_accept_resent():
    c = sqlite3.connect(":memory:")
    c.executescript(
        "create table outbound(out_id, status); create table messages(msg_id, direction);"
        "create table events(kind, body);"
        "insert into outbound values('o1','withdrawn'),('o2','sent');"
        "insert into messages values('o2','out'),('o2','out');"
    )
    assert _resend_problems(c) == ["message_sent_twice: o2 x2 (messages table)"]
    c.execute("insert into messages values('o1','out')")
    assert any(x.startswith("withdrawn_accept_sent: o1") for x in _resend_problems(c))
