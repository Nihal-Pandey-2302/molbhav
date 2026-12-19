"""Stage timebox (stub models): the live round reaches the owner's choice by the deadline whatever the judges do."""
import os
import threading
import time
from datetime import UTC, datetime

from molbhav.agent.live import start
from molbhav.agent.live.session import TIMEBOX_LINE
from molbhav.store import Store

SIDS = ["S01", "S02", "S03", "S04", "S05"]


def _req(**settings):
    return {"item": {"sku": "TMT-12-FE500D"}, "qty": 2, "unit": "tonne", "need_by": "2026-12-18", "site": "Hadapsar site",
            "limits": {"target": 64200, "walk_away": 68800}, "suppliers": dict.fromkeys(SIDS, "human"),
            "settings": {"engine": "stub", "approve": "auto-deny", "answer_wait_s": 120, "stage_quiet_s": 100, **settings}}


def _person(tmp, rid, sid, plan, t0):
    """plan: [(seconds after the start, rate per kg)]: typed once our first message to this supplier is out."""
    for at, rate in plan:
        for _ in range(900):
            time.sleep(0.1)
            p = tmp / rid / "run.db"
            if not p.exists() or time.time() - t0 < at:
                continue
            s = Store(p, rid, live=True)
            sent = any(e["kind"] == "message_out" and e["supplier_id"] == sid for e in s.events_since(0))
            if sent:
                s.db.execute("insert into human_inbound(run_id, thread_id, text, ts, kind) values(?,?,?,?,?)",
                             (rid, f"{rid}-{sid}", f"Rs {rate:g}/kg, GST extra, freight included",
                              datetime.now(UTC).isoformat(), "text"))
                s.db.commit()
                s.close()
                break
            s.close()


def _run(tmp_path, monkeypatch, rid, settings, plans):
    # the stub reads only simulated suppliers: typed text goes to the regex reader (the worker is a subprocess: sitecustomize)
    (tmp_path / "sc").mkdir()
    (tmp_path / "sc" / "sitecustomize.py").write_text(
        "from molbhav.negotiate import stubs\nfrom molbhav.negotiate.fixture_intake import FixtureIntake\n"
        "_o = stubs.StubIntake.extract\nstubs.StubIntake.extract = lambda self, m: _o(self, m) or FixtureIntake().extract(m)\n")
    monkeypatch.setenv("PYTHONPATH", f"{tmp_path / 'sc'}:" + os.environ.get("PYTHONPATH", ""))
    t0 = time.time()
    ts = [threading.Thread(target=_person, args=(tmp_path, rid, s, p, t0), daemon=True) for s, p in plans.items()]
    [t.start() for t in ts]
    start(_req(**settings), tmp_path, rid, foreground=True)
    took = time.time() - t0
    s = Store(tmp_path / rid / "run.db", rid, live=True)
    ev, sess = s.events_since(0), s.session()
    s.close()
    return ev, sess, took


def _closing(ev):
    return {e["supplier_id"]: e["body"]["text"] for e in ev if e["kind"] == "message_out" and "timebox" in e["body"].get("out_id", "")
            and e["body"].get("status", "sent") != "blocked"}


def _is_closing_line(text):
    return text in TIMEBOX_LINE.values()


def test_a_judge_who_never_replies_does_not_hold_the_round(tmp_path, monkeypatch):
    # S01 quotes inside the walk-away and goes quiet; the rest never write. At the deadline S01's complete offer goes to the owner.
    ev, sess, took = _run(tmp_path, monkeypatch, "tb1", {"stage_timebox_s": 6}, {"S01": [(0, 57.2)]})
    appr = [e for e in ev if e["kind"] == "approval_needed"]
    assert len(appr) == 1 and appr[0]["body"]["po"]["supplier_id"] == "S01"
    assert appr[0]["body"]["po"]["lines"][0]["landed_per_unit"] <= 68800
    cl = _closing(ev)
    assert set(cl) == set(SIDS) and all(_is_closing_line(t) for t in cl.values())
    assert not any(ch.isdigit() for t in cl.values() for ch in t)  # no figure, no invented reason
    assert any(e["kind"] == "notice" and e["body"].get("code") == "stage_timebox" for e in ev)
    assert took < 60 and sess["status"] == "done"


def test_a_reply_after_the_deadline_is_recorded_not_answered(tmp_path, monkeypatch):
    ev, sess, took = _run(tmp_path, monkeypatch, "tb2", {"stage_timebox_s": 5, "approve": "ask", "approval_timeout_s": 12},  # noqa: RUF059
                          {"S01": [(0, 57.2)], "S02": [(9, 54.0)]})  # S02 answers 4 s after the deadline, far cheaper
    late = [e for e in ev if e["kind"] == "message_in" and e["supplier_id"] == "S02"]
    assert late and late[0]["body"].get("after_timebox")
    # S02 got the closing line only; nothing was sent to it after its late reply, and no second order
    outs = [e for e in ev if e["kind"] == "message_out" and e["supplier_id"] == "S02"]
    assert outs[-1]["id"] < late[0]["id"] and _is_closing_line(outs[-1]["body"]["text"])
    assert len([e for e in ev if e["kind"] == "approval_needed"]) == 1
    assert not any(e["kind"] == "quote" and e["supplier_id"] == "S02" for e in ev)


def test_all_five_stalling_ends_with_no_forced_deal(tmp_path, monkeypatch):
    ev, sess, took = _run(tmp_path, monkeypatch, "tb3", {"stage_timebox_s": 4}, {})  # noqa: RUF059
    assert set(_closing(ev)) == set(SIDS)
    assert any(e["kind"] == "notice" and e["body"].get("code") == "timebox_no_offer" for e in ev)
    assert not any(e["kind"] in ("approval_needed", "po_created") for e in ev)
    assert took < 40


def test_the_timebox_is_off_by_default():
    from molbhav.agent.live.settings import DEFAULTS, merge

    assert DEFAULTS["stage_timebox_s"] == 0 and merge({})["stage_timebox_s"] == 0


def test_the_clock_starts_at_the_first_reply_and_the_deadline_is_published():
    from molbhav.agent.live.settings import limits_data

    t0 = 1_800_000_000.0
    d = limits_data({"stage_timebox_s": 150}, t0)
    assert d["stage_closes_at"] is None and d["stage_latest_at"].startswith("2027-01-15")  # no reply yet: only the 2 x cap
    d2 = limits_data({"stage_timebox_s": 150}, t0, t0 + 30)
    assert d2["stage_closes_at"] == datetime.fromtimestamp(t0 + 180, UTC).isoformat(timespec="seconds")
    assert "stage_closes_at" not in limits_data({}, t0)  # off: no field, no countdown


def test_the_anchor_is_the_first_reply_not_the_start(tmp_path, monkeypatch):
    # first reply 4 s in, timebox 5 s: the round closes ~9 s after the start, not 5 s
    ev, sess, took = _run(tmp_path, monkeypatch, "tb4", {"stage_timebox_s": 5}, {"S01": [(4, 57.2)]})  # noqa: RUF059
    lim = [e for e in ev if e["kind"] == "limits"]
    assert len(lim) == 2 and lim[-1]["body"]["stage_closes_at"]
    nb = next(e for e in ev if e["kind"] == "notice" and e["body"].get("code") == "stage_timebox")
    first_in = next(e for e in ev if e["kind"] == "message_in")
    dt = datetime.fromisoformat(nb["ts"]) - datetime.fromisoformat(first_in["ts"])
    assert 4.5 <= dt.total_seconds() <= 9


def test_with_no_reply_at_all_it_fires_at_twice_the_timebox(tmp_path, monkeypatch):
    ev, sess, took = _run(tmp_path, monkeypatch, "tb5", {"stage_timebox_s": 3}, {})  # noqa: RUF059
    assert 5.5 <= took <= 25 and any(e["body"].get("code") == "timebox_no_offer" for e in ev if e["kind"] == "notice")
