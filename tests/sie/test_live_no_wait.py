"""Live mode never waits for the container: no restart, no load wait, no queue behind a measurement."""

import time

import pytest

from molbhav.sie import book
from molbhav.sie import client as c
from molbhav.sie import serverless as sl


@pytest.fixture
def live(tmp_path, monkeypatch):
    monkeypatch.setenv("MOLBHAV_LOCK_DIR", str(tmp_path))
    monkeypatch.setenv("MOLBHAV_SIE_MODE", "live")
    monkeypatch.setattr(c, "LOCK_PATH", tmp_path / "sie.lock")
    monkeypatch.setattr(c, "_warm_started", {})
    kicked = []
    monkeypatch.setattr(c, "_kick_warm", lambda m: kicked.append(m))
    return kicked


def test_a_model_that_is_not_loaded_raises_at_once_and_warms_in_the_background(live, monkeypatch):
    monkeypatch.setattr(c, "is_resident", lambda m: False)
    # a measurement holds the lock exclusively the whole time
    import fcntl

    held = (c.LOCK_PATH).open("a")
    fcntl.flock(held, fcntl.LOCK_EX)
    t = time.time()
    with pytest.raises(c.LiveNotResident), c.sie_lock("knowledgator/gliclass-multilang-ultra"):
        pass
    assert time.time() - t < 0.5 and live == ["knowledgator/gliclass-multilang-ultra"]
    fcntl.flock(held, fcntl.LOCK_UN)


def test_resident_model_takes_no_lock(live, monkeypatch):
    monkeypatch.setattr(c, "is_resident", lambda m: True)
    import fcntl

    held = c.LOCK_PATH.open("a")
    fcntl.flock(held, fcntl.LOCK_EX)
    t = time.time()
    with c.sie_lock("BAAI/bge-m3"):
        pass
    assert time.time() - t < 0.5
    fcntl.flock(held, fcntl.LOCK_UN)


def test_no_restart_while_a_live_session_is_registered(live, monkeypatch):
    c._refuse_if_live()  # nothing registered: allowed
    book.live_start("t-live")
    try:
        with pytest.raises(c.RestartRefused):
            c._refuse_if_live()
        monkeypatch.setenv("SIE_RESTART_DURING_LIVE", "on")
        c._refuse_if_live()  # the explicit override
    finally:
        book.live_end("t-live")


def test_reranker_is_stood_in_by_serverless_when_not_loaded(live, monkeypatch):
    s = c.Sie.__new__(c.Sie)
    s._remote = object()
    monkeypatch.setattr(sl, "budget_ok", lambda: True)
    monkeypatch.setattr(c, "is_resident", lambda m: False)
    assert s._remote_ok("BAAI/bge-reranker-v2-m3")
    monkeypatch.setattr(c, "is_resident", lambda m: True)
    assert not s._remote_ok("BAAI/bge-reranker-v2-m3")  # loaded: the measured local reranker answers


def test_callers_fall_back_when_the_classifier_is_not_loaded(live, monkeypatch):
    from molbhav.intake.intent import classify_intent
    from molbhav.sie.guard import guard

    class Cold:
        def extract(self, *a, **k):
            raise c.LiveNotResident("cold")

    monkeypatch.setenv("SIE_USAGE_PATH", str(live and "/tmp/claude-1000/s/880389419672/scratchpad/lnr.jsonl" or ""))
    monkeypatch.delenv("MOLBHAV_INTENT_MODEL", raising=False)
    monkeypatch.delenv("MOLBHAV_GUARD_MODEL", raising=False)
    assert classify_intent("rate 55", Cold()) == ("other", 0.0)
    assert guard("rate 55 per kg", client=Cold())[0] == "block"
