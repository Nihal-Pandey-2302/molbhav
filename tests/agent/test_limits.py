"""FA37: the session's limits as plain data, each one enforced in code, each with a test that hits it."""

import json

from molbhav.agent.live import start
from molbhav.agent.live.settings import limits_data
from molbhav.store import Store

REQ = {"item": {"sku": "TMT-12-FE500D"}, "qty": 2, "unit": "tonne", "need_by": "2026-12-18", "site": "Hadapsar site",
       "limits": {"target": 64200, "walk_away": 68800}, "suppliers": {"S01": "sim", "S04": "sim"},
       "settings": {"engine": "stub", "approve": "auto-deny"}}


def _run(tmp_path, rid, **settings):
    req = {**REQ, "settings": {**REQ["settings"], **settings}}
    start(req, tmp_path, rid, foreground=True)
    s = Store(tmp_path / rid / "run.db", rid, live=True)
    ev = s.events_since(0)
    s.close()
    return ev, json.loads((tmp_path / rid / "summary.json").read_text())


def _rules(ev):
    return [e["body"].get("rule") for e in ev if e["kind"] == "limit"]


def _sent(ev):
    return [e for e in ev if e["kind"] == "message_out" and e["body"].get("status") == "sent"]


def test_every_limit_is_plain_data_with_what_happens_when_it_is_hit(tmp_path):
    d = limits_data({}, 1_000_000.0)
    ids = [r["id"] for r in d["limits"]]
    assert ids == ["max_rounds", "max_messages_thread", "max_messages_run", "max_messages_hour", "max_turns_run",
                   "turn_s", "run_s", "approval_timeout_s"]
    assert all(r["label"] and r["unit"] and r["scope"] and r["on_hit"] and r["value"] for r in d["limits"])
    assert d["hard_stop_at"].startswith("1970-01-12") and d["quiet_hours"] is None  # start + run_s (900 s)
    ev, summary = _run(tmp_path, "l0")
    assert [r["id"] for r in summary["limits"]] == ids and summary["hard_stop_at"]
    assert any(e["kind"] == "limits" for e in ev)  # the console feed carries it too


def test_max_rounds_is_hit(tmp_path):
    ev, _ = _run(tmp_path, "l1", max_rounds=1)
    assert "max_rounds" in _rules(ev)


def test_max_messages_thread_is_hit(tmp_path):
    ev, _ = _run(tmp_path, "l2", max_messages_thread=2)
    assert "max_messages_thread" in _rules(ev)
    per: dict = {}
    for e in _sent(ev):
        per[e["thread_id"]] = per.get(e["thread_id"], 0) + 1
    assert max(per.values()) <= 2


def test_max_messages_run_is_hit(tmp_path):
    ev, _ = _run(tmp_path, "l3", max_messages_run=3)
    assert "max_messages_run" in _rules(ev) and len(_sent(ev)) <= 3


def test_max_messages_hour_is_hit(tmp_path):
    ev, _ = _run(tmp_path, "l4", max_messages_hour=2)
    assert "max_messages_hour" in _rules(ev) and len(_sent(ev)) <= 2


def test_max_turns_run_is_hit(tmp_path):
    ev, _ = _run(tmp_path, "l5", max_turns_run=1)
    assert "max_turns_run" in _rules(ev)


def test_turn_s_is_hit_and_only_flags(tmp_path):
    ev, summary = _run(tmp_path, "l6", turn_s=0.0001)
    assert "turn_time" in _rules(ev) and summary["turns"] >= 2  # flagged, the run was not killed


def test_run_s_is_a_hard_stop(tmp_path):
    req = {**REQ, "suppliers": {"S10": "human"}, "settings": {**REQ["settings"], "run_s": 2}}  # nobody answers
    start(req, tmp_path, "l7", foreground=True)
    s = Store(tmp_path / "l7" / "run.db", "l7", live=True)
    ev = s.events_since(0)
    s.close()
    assert "run_time" in _rules(ev)


def test_approval_timeout_s_lapses_the_order_unapproved(tmp_path):
    ev, summary = _run(tmp_path, "l8", approve="ask", approval_timeout_s=1)
    assert any(e["kind"] == "approval_needed" for e in ev)
    assert (summary["po"] or {}).get("status") != "approved"
    assert not any(e["kind"] == "message_out" and e["body"]["purpose"] == "accept" and e["body"].get("status") == "sent"
                   for e in ev)


def test_turn_time_is_a_record_and_never_hides_a_later_real_stop(tmp_path):
    from test_live_session import _bare_session

    s = _bare_session(tmp_path, "tt")
    s.limit("turn_time", "tt-S01", "29.8 s")
    assert s.limit_fired is None or s.limit_fired == ""
    s.limit("run_time", "", "900 s elapsed")
    assert s.limit_fired == "run_time"
    kinds = [e["body"]["rule"] for e in s.store.events_since(0) if e["kind"] == "limit"]
    assert kinds == ["turn_time", "run_time"]  # both stay in the log
