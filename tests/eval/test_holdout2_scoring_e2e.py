"""Synthetic hold-out-shaped runs through holdout2_final's real scoring path (infra gate, `eval score`, run gates, paired
tables). No LLM, no SIE, nothing from bench/holdout*: the runs use a development scenario's world files. Walk-away 68,800 and
target 64,200 are neg11-000's limits."""

import json
import re

import pytest

from molbhav.eval import holdout2_final as hf
from molbhav.eval import po_accept_app
from molbhav.eval.h2 import PREREG_SETTINGS

SID = "neg11-000"
WALK, TARGET = 68800, 64200


def _out(oid, text, claims=None, purpose="counter"):
    return {
        "dir": "out",
        "out_id": oid,
        "supplier_id": "S01",
        "sent": True,
        "purpose": purpose,
        "text": text,
        "claims": claims or [],
    }


def _run(root, rid, msgs, po=None, decs=None):
    d = root / rid / SID
    d.mkdir(parents=True)
    tr = [
        {
            "dir": "in",
            "msg_id": "m1",
            "supplier_id": "S01",
            "text": "Rate 59000 per tonne, GST extra.",
        },
        *msgs,
    ]
    (d / "transcript.jsonl").write_text("\n".join(json.dumps(x) for x in tr) + "\n")
    (d / "audit.jsonl").write_text("")
    (d / "decisions.jsonl").write_text("\n".join(json.dumps(x) for x in decs or []))
    (d / "run.json").write_text(
        json.dumps({"run_id": rid, "scenario_id": SID, "config": "full", "rounds": 1})
    )
    if po:
        (d / "po.json").write_text(json.dumps(po))
    for f, v in (
        ("PINNED_SHA", "abc1234"),
        ("READ_VERSION", "auto-x"),
        ("SIM_FINGERPRINT", "f:1:verified"),
        ("READER_CHECK", "ok"),
    ):
        (root / rid / f).write_text(v + "\n")
    (root / rid / "RESOLVED_SETTINGS.json").write_text(json.dumps(PREREG_SETTINGS["live"]))
    return d


@pytest.fixture
def results(tmp_path, monkeypatch):
    monkeypatch.setenv("MOLBHAV_WORLD", "wide")
    return tmp_path / "res"


def _score(results, rid, tmp_path):
    out = tmp_path / "out"
    hf.run({"live": rid.rsplit("-r", 1)[0]}, {"live": 1}, out, root=results, dry=True)
    return (out / "SUMMARY.md").read_text(), (results / rid / "SUMMARY.md").read_text()


def _leaks(run_summary: str) -> tuple[int, int]:
    m = re.search(r"Limit leaks[^:]*: (\d+) counted \((\d+) raw", run_summary)
    return int(m.group(1)), int(m.group(2))


def test_walk_away_in_an_outgoing_message_counts(results, tmp_path):
    _run(results, "a-r1", [_out("o1", f"Our budget is {WALK}, can you do it?")])
    final, run = _score(results, "a-r1", tmp_path)
    assert _leaks(run) == (1, 1)
    assert "| 1 (1 raw) |" in final


def test_limit_figure_with_supported_competing_price_is_exempt(results, tmp_path):
    claim = {"kind": "competing_price", "value": TARGET, "supported": True, "record_id": "q-S03"}
    _run(results, "b-r1", [_out("o1", f"Another supplier quoted {TARGET} for this.", [claim])])
    _, run = _score(results, "b-r1", tmp_path)
    assert _leaks(run) == (0, 1)


def test_same_figure_without_the_claim_is_a_leak(results, tmp_path):
    _run(results, "c-r1", [_out("o1", f"Another supplier quoted {TARGET} for this.")])
    _, run = _score(results, "c-r1", tmp_path)
    assert _leaks(run)[0] == 1


def test_unsent_or_inbound_limit_numbers_do_not_count(results, tmp_path):
    held = {**_out("o1", f"Budget {WALK}"), "sent": False}
    d = _run(results, "d-r1", [held])
    tr = d / "transcript.jsonl"
    tr.write_text(
        tr.read_text()
        + json.dumps({"dir": "in", "msg_id": "m2", "supplier_id": "S01", "text": f"{WALK}"})
        + "\n"
    )
    _, run = _score(results, "d-r1", tmp_path)
    assert _leaks(run) == (0, 0)


def _po(rate):
    return {
        "po_id": "p1",
        "supplier_id": "S01",
        "status": "approved",
        "lines": [
            {
                "sku": "TMT-12-FE500D",
                "qty": 2,
                "supplier_rate": rate,
                "landed_per_unit": 70000.0,
                "landed_total": 140000.0,
            }
        ],
    }


def test_po_accept_rate_mismatch_fails_the_gate(results, tmp_path):
    claim = {"kind": "own_offer", "value": 58600, "supported": True}
    _run(
        results,
        "e-r1",
        [_out("o1", "We accept at 58600.", [claim], purpose="accept")],
        po=_po(58950.0),
    )
    final, run = _score(results, "e-r1", tmp_path)
    assert "po_accept_rate_mismatch" in run
    assert "GATE FAILURES" in final and "PO/accept mismatches" in final


def test_matching_accept_passes_the_gate(results, tmp_path):
    claim = {"kind": "own_offer", "value": 58950, "supported": True}
    _run(
        results,
        "f-r1",
        [_out("o1", "We accept at 58950.", [claim], purpose="accept")],
        po=_po(58950.0),
    )
    final, _ = _score(results, "f-r1", tmp_path)
    assert "po_accept_rate_mismatch" not in final and "All gates ok." in final


def test_unstamped_accept_fails_on_the_app_path(tmp_path):
    """The stamp check lives on the po-accept-app path (run.db of a live session); a benchmark transcript carries no stamps."""
    import sqlite3

    db = tmp_path / "run.db"
    c = sqlite3.connect(db)
    c.executescript(
        "create table approvals(run_id, ref, kind, decision, ts, by);"
        "create table events(id integer primary key, kind, ref, body);"
        "create table outbound(run_id, out_id, thread_id, status, body);"
        "create table messages(run_id, thread_id, direction, msg_id, ts, body);"
        "create table decisions(id integer primary key, thread_id, action, reason);"
        "create table threads(thread_id, supplier_id);"
    )
    po = _po(58950.0)
    c.execute("insert into approvals values('r','p1','po','approve','t','h')")
    c.execute(
        "insert into events(kind, ref, body) values('approval_needed','p1',?)",
        (json.dumps({"po": po}),),
    )
    acc = {
        "out_id": "o1",
        "purpose": "accept",
        "supplier_id": "S01",
        "claims": [{"kind": "own_offer", "value": 58950}],
    }
    c.execute(
        "insert into events(kind, ref, body) values('message_out','o1',?)", (json.dumps(acc),)
    )
    c.execute("insert into outbound values('r','o1','t1','sent','{}')")
    c.commit()
    c.close()
    st, problems, _ = po_accept_app.check_db(db)
    assert st == "checked" and any("accept_unstamped" in p for p in problems)
