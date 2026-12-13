import multiprocessing as mp
import os
import threading
import time

import pytest

from molbhav.sie import book as B


@pytest.fixture(autouse=True)
def _dir(tmp_path, monkeypatch):
    monkeypatch.setenv("MOLBHAV_LOCK_DIR", str(tmp_path))


def _hold(d, started, secs):
    os.environ["MOLBHAV_LOCK_DIR"] = d
    with B.book("held elsewhere", role="x", quiet=True):
        started.set()
        time.sleep(secs)


def test_one_job_at_a_time_and_holder_is_visible(tmp_path):
    started = mp.Event()
    p = mp.Process(target=_hold, args=(str(tmp_path), started, 1.5))
    p.start()
    assert started.wait(10)
    h = B.holder()
    assert h and h["what"] == "held elsewhere" and h["role"] == "x"
    t = time.time()
    with B.book("mine", quiet=True):
        assert time.time() - t > 0.8  # it waited for the first job
        assert B.holder()["what"] == "mine"
    p.join()
    assert B.holder() is None


def test_timeout_names_the_holder(tmp_path):
    started = mp.Event()
    p = mp.Process(target=_hold, args=(str(tmp_path), started, 3))
    p.start()
    assert started.wait(10)
    with (
        pytest.raises(TimeoutError, match="held elsewhere"),
        B.book("x", timeout_s=0.5, quiet=True),
    ):
        pass
    p.join()


def test_a_dead_holder_does_not_block_and_its_info_is_ignored(tmp_path):
    (tmp_path / "sie-job.json").write_text('{"pid": 2147483000, "what": "ghost", "role": "eval"}')
    assert B.holder() is None
    with B.book("fresh", timeout_s=1, quiet=True):
        pass


def test_checkpoint_returns_at_once_without_a_live_session():
    assert B.checkpoint() < 0.5


def test_checkpoint_yields_until_the_live_session_ends():
    B.live_start("run1")
    assert [a["run_id"] for a in B.live_active()] == ["run1"]
    threading.Timer(1.0, B.live_end, args=("run1",)).start()
    waited = B.checkpoint(poll_s=0.1)
    assert 0.8 < waited < 3 and B.live_active() == []


def test_a_live_flag_from_a_dead_process_is_cleared(tmp_path):
    d = tmp_path / "sie-live"
    d.mkdir()
    (d / "ghost.json").write_text('{"pid": 2147483000, "run_id": "ghost"}')
    assert B.live_active() == [] and not (d / "ghost.json").exists()
    assert B.checkpoint() < 0.5


def test_cli_status_and_run(tmp_path, capsys):
    assert B.main(["status"]) == 0 and "none" in capsys.readouterr().out
    assert B.main(["run", "echo job", "--", "true"]) == 0
    assert B.holder() is None


def test_registered_live_process_is_live_mode_and_others_yield_before_the_lock(tmp_path, monkeypatch):
    from molbhav.sie import book
    from molbhav.sie import client as c
    from molbhav.sie import serverless as sl

    monkeypatch.setenv("MOLBHAV_LOCK_DIR", str(tmp_path))
    monkeypatch.delenv("MOLBHAV_SIE_MODE", raising=False)
    assert not sl.live_mode()
    book.live_start("t1")
    try:
        assert sl.live_mode()
    finally:
        book.live_end("t1")
    assert not sl.live_mode()
    calls = []
    monkeypatch.setattr(book, "checkpoint", lambda *a, **k: calls.append(1) or 0.0)
    monkeypatch.setattr(c, "LOCK_PATH", tmp_path / "sie.lock")
    monkeypatch.setattr(c, "is_resident", lambda m: True)
    with c.sie_lock("BAAI/bge-m3"):
        pass
    assert calls == [1]  # a non-live process checks for live sessions before every locked call
