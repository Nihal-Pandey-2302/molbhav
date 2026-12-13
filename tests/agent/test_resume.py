"""FA28: a session whose process died is picked up again from run.db: threads, open owner questions, the order
waiting for the owner, the run's clock; nothing is sent twice."""

from test_live_session import REQ, _bare_session

from molbhav.agent.live.session import LiveSession


def _reborn(tmp_path, rid, settings=None):
    """A new process: a fresh session object over the same folder (nothing carried over in memory)."""
    s = LiveSession(tmp_path / rid, {**REQ, "settings": {**REQ["settings"], **(settings or {})}})
    s.store.set_session(status="running")
    from molbhav.agent.live import plan as planmod

    s.plan = planmod.build(s.request, s.settings, rid)
    s._submit = lambda *a, **k: s.resubmitted.append(a)  # type: ignore[method-assign]
    s.resubmitted = []
    return s


def _sent(s):
    return [r for r in s.store.messages_in_order() if r["direction"] == "out"]


def test_killed_while_waiting_for_replies_resumes_without_a_second_enquiry(tmp_path):
    s = _bare_session(tmp_path, "k1")
    sent_before = len(_sent(s))
    assert sent_before >= 2 and s.resumable()
    s.store.close()  # the process is gone
    r = _reborn(tmp_path, "k1")
    assert r.resumable()
    r._restore()
    r._resume_turns()
    assert len(_sent(r)) == sent_before  # no enquiry twice
    assert len(r.resubmitted) == sent_before  # every supplier who owes a reply is asked to answer again
    assert len(r.state.threads) == sent_before
    # and the same enquiries delivered again are skipped by the outbox


def test_killed_with_an_owner_question_open_keeps_the_question(tmp_path):
    s = _bare_session(tmp_path, "k2")
    th = next(iter(s.state.threads.values()))
    qid = s.store.ask_owner("hold_decision", "decide?", {"facts": {}})
    s.hold_questions[qid] = {"thread": th.thread_id, "sid": th.supplier_id}
    s._checkpoint()
    s.store.close()
    r = _reborn(tmp_path, "k2")
    r._restore()
    assert qid in r.hold_questions and r.hold_questions[qid]["sid"] == th.supplier_id


def test_killed_with_an_order_waiting_resumes_it_and_approve_sends_the_accept_once(tmp_path):
    from test_live_session import _walk_setup

    from molbhav.ledger import landed_cost
    from molbhav.negotiate.engine import _accept

    s, th, _d, _m = _walk_setup(tmp_path, "k3", 50000.0)
    with s.lock:
        s.pending.clear()
        th.landed = landed_cost(th.quote, s.plan.world.buyer, s.plan.world.catalogue[s.state.requirement.sku],
                                s.state.today)
        s.state, _dec, outs = _accept(s.state, th, s.svc, "test")
        s.deliver(outs)  # the acceptance is held for the owner, as in a live run
        assert th.thread_id in s.pending and s._maybe_raise(force=True)
    po_id = s.po_open["po"].po_id
    s._checkpoint()
    s.store.close()
    r = _reborn(tmp_path, "k3", {"approve": "ask"})
    r._restore()
    assert r.po_open and r.po_open["po"].po_id == po_id and r.po_open["po"].status == "awaiting_approval"
    assert th.thread_id in r.pending  # the acceptance still waits for the owner
    r.store.db.execute("insert into approvals(run_id,ref,decision) values(?,?,?)", (r.store.run_id, po_id, "approve"))
    r.store.db.commit()
    assert r._poll_approval() is True
    accepts = [x for x in _sent(r) if x["body"].get("purpose") == "accept"]
    assert len(accepts) == 1
    assert r._poll_approval() in (True, False) and len([x for x in _sent(r) if x["body"].get("purpose") == "accept"]) == 1


def test_the_runs_clock_keeps_counting_after_a_restart(tmp_path):
    s = _bare_session(tmp_path, "k4")
    s.store.set_session(elapsed_s=500.0)
    s.store.close()
    r = _reborn(tmp_path, "k4")
    r._restore()
    import time

    assert 499 < time.time() - r.t0 < 510


def test_resume_all_skips_sessions_older_than_max_age(tmp_path, monkeypatch):
    """Ship/coord: old rehearsal sessions left 'running' must not wake up on the day."""
    from datetime import UTC, datetime, timedelta

    from molbhav.agent import live
    from molbhav.store import Store

    now = datetime.now(UTC)
    names = {"new": f"live-{now - timedelta(minutes=30):%Y%m%d-%H%M%S}-aaaa",
             "old": f"live-{now - timedelta(hours=5):%Y%m%d-%H%M%S}-bbbb", "odd": "live-garbage"}
    for n in names.values():
        s = Store(tmp_path / n / "run.db", n, live=True)
        s.set_session(status="running")
        s.close()
    started = []
    monkeypatch.setattr(live.subprocess, "Popen", lambda cmd, **kw: started.append(cmd))
    assert live.resume_all(tmp_path, max_age_s=7200) == [names["new"]]
    started.clear()
    assert sorted(live.resume_all(tmp_path)) == sorted(names.values())  # no limit: as before
