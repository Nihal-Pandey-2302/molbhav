import multiprocessing as mp
import time

from molbhav.sie import client


def _hold(path, started, secs):
    client.LOCK_PATH = type(client.LOCK_PATH)(path)
    with client.heavy_lock("openai/whisper-large-v3-turbo"):
        started.set()
        time.sleep(secs)


def test_light_models_skip_lock(tmp_path, monkeypatch):
    monkeypatch.setattr(client, "LOCK_PATH", tmp_path / "l.lock")
    with client.heavy_lock("BAAI/bge-m3"):
        pass
    assert not (tmp_path / "l.lock").exists()


def test_heavy_lock_is_exclusive_across_processes(tmp_path, monkeypatch):
    path = str(tmp_path / "l.lock")
    monkeypatch.setattr(client, "LOCK_PATH", type(client.LOCK_PATH)(path))
    started = mp.Event()
    p = mp.Process(target=_hold, args=(path, started, 1.5))
    p.start()
    assert started.wait(10)
    t = time.time()
    with client.heavy_lock("docling"):
        waited = time.time() - t
    p.join()
    assert waited > 0.8


def test_heavy_lock_times_out(tmp_path, monkeypatch):
    import pytest

    path = str(tmp_path / "l.lock")
    monkeypatch.setattr(client, "LOCK_PATH", type(client.LOCK_PATH)(path))
    started = mp.Event()
    p = mp.Process(target=_hold, args=(path, started, 3))
    p.start()
    assert started.wait(10)
    with pytest.raises(TimeoutError), client.heavy_lock("docling", timeout_s=1):
        pass
    p.join()
