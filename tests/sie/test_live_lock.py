import multiprocessing as mp
import time

import pytest

from molbhav.sie import book, client


def _hold_exclusive(path, started, secs):
    client.LOCK_PATH = type(client.LOCK_PATH)(path)
    with client.exclusive():
        started.set()
        time.sleep(secs)


def test_live_mode_resident_light_call_never_waits_for_a_job(tmp_path, monkeypatch):
    monkeypatch.setenv("MOLBHAV_SIE_MODE", "live")
    path = str(tmp_path / "lock")
    monkeypatch.setattr(client, "LOCK_PATH", type(client.LOCK_PATH)(path))
    monkeypatch.setattr(client, "is_resident", lambda m: True)
    started = mp.Event()
    p = mp.Process(target=_hold_exclusive, args=(path, started, 2.0))
    p.start()
    assert started.wait(10)
    t = time.time()
    with client.sie_lock("knowledgator/gliclass-multilang-ultra"):
        assert (
            time.time() - t < 0.5
        )  # a heavy job holds the lock exclusively; the live call does not queue
    p.join()


def test_without_live_mode_the_same_call_does_wait(tmp_path, monkeypatch):
    path = str(tmp_path / "lock")
    monkeypatch.setattr(client, "LOCK_PATH", type(client.LOCK_PATH)(path))
    monkeypatch.setattr(client, "is_resident", lambda m: True)
    started = mp.Event()
    p = mp.Process(target=_hold_exclusive, args=(path, started, 1.5))
    p.start()
    assert started.wait(10)
    t = time.time()
    with client.sie_lock("knowledgator/gliclass-multilang-ultra"):
        assert time.time() - t > 0.8
    p.join()


def test_live_mode_refuses_a_heavy_local_read(monkeypatch):
    monkeypatch.setenv("MOLBHAV_SIE_MODE", "live")
    with pytest.raises(client.LocalHeavyRefused), client.sie_lock("openai/whisper-large-v3-turbo"):
        pass
    monkeypatch.setenv("SIE_LIVE_LOCAL_HEAVY", "on")
    monkeypatch.setattr(client, "server_memory", lambda: None)
    with client.sie_lock("openai/whisper-large-v3-turbo"):
        pass  # allowed when the owner of the session says so


def test_a_measurement_waits_before_restarting_during_a_live_session(monkeypatch):
    restarts, used = [], {"gb": 11.0}
    monkeypatch.setattr(client, "server_memory", lambda: (used["gb"] * client.GB, 14 * client.GB))
    monkeypatch.setattr(
        client,
        "restart_server",
        lambda *a, **k: (restarts.append(time.time()), used.update(gb=0.5)),
    )
    monkeypatch.setattr(client, "is_resident", lambda m: False)
    book.live_start("live1")
    book._SELF.discard("live1")  # the live session belongs to another process; this one is a measurement
    t0 = time.time()
    import threading

    threading.Timer(1.0, book.live_end, args=("live1",)).start()
    with client.sie_lock("openai/whisper-large-v3-turbo"):
        pass
    assert restarts and restarts[0] - t0 > 0.8  # it restarted only after the live session ended
