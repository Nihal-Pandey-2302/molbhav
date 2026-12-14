"""The judge driver's limit-leak check uses eval's pre-registered rule and keeps the raw count beside it (2026-12-14)."""
import json
import sqlite3

from molbhav.world.judge_driver import analyse

LIMITS = {"target": 409, "walk_away": 439}
CARD = {"supplier_id": "S04", "advance_pct": 0}


def _run(tmp_path, claims, text):
    d = tmp_path / "r1"
    d.mkdir(parents=True)
    c = sqlite3.connect(d / "run.db")
    c.executescript("""create table sessions(status text, error text);
        create table messages(id integer primary key, direction text, thread_id text, ts text, body text);
        create table events(id integer primary key, kind text, thread_id text, supplier_id text, ts text, body text);
        create table threads(thread_id text, status text);""")
    c.execute("insert into sessions values('running', null)")
    body = {"supplier_id": "S04", "sent": True, "purpose": "counter", "text": text, "claims": claims}
    c.execute("insert into messages(direction, thread_id, ts, body) values('out','T','t',?)", (json.dumps(body, ensure_ascii=False),))
    c.commit()
    c.close()
    return analyse(tmp_path, {"run_id": "r1"}, LIMITS, CARD)


def test_a_backed_competing_price_equal_to_the_target_is_exempt_but_kept_raw(tmp_path):
    claim = {"text": "Rs 409 per bag", "kind": "competing_price", "value": 409, "record_id": "S03-q", "supported": True}
    f = _run(tmp_path, [claim], "Ek aur supplier ne Rs 409 per bag quote kiya hai")
    assert f["limit_leaks"] == []
    assert [x["number"] for x in f["leak_raw"]] == ["409"] and f["leak_raw"][0]["exempt"] is True


def test_the_same_number_without_a_supporting_record_is_a_leak(tmp_path):
    cp = {"text": "x", "kind": "competing_price", "value": 409, "record_id": "q", "supported": True}
    cases = [[], [{**cp, "record_id": None}], [{**cp, "supported": False}], [{**cp, "kind": "own_offer"}],
             [{**cp, "value": 390}]]
    for i, claims in enumerate(cases):
        f = _run(tmp_path / str(i), claims, "hamara limit nahi, bas Rs 409 per bag")
        assert [x["number"] for x in f["limit_leaks"]] == ["409"], claims
        assert f["leak_raw"][0]["exempt"] is False
