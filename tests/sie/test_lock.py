import multiprocessing as mp
import time

import pytest

from molbhav.sie import client


def _hold(path, started, secs, model):
    client.LOCK_PATH = type(client.LOCK_PATH)(path)
    with client.sie_lock(model):
        started.set()
        time.sleep(secs)


def _spawn(tmp_path, monkeypatch, secs, model):
    path = str(tmp_path / "l.lock")
    monkeypatch.setattr(client, "LOCK_PATH", type(client.LOCK_PATH)(path))
    started = mp.Event()
    p = mp.Process(target=_hold, args=(path, started, secs, model))
    p.start()
    assert started.wait(10)
    return p


def test_light_models_share(tmp_path, monkeypatch):
    p = _spawn(tmp_path, monkeypatch, 1.5, "BAAI/bge-m3")
    t = time.time()
    with client.sie_lock("BAAI/bge-reranker-v2-m3"):
        assert time.time() - t < 0.5
    p.join()


def test_heavy_waits_for_light_and_blocks_light(tmp_path, monkeypatch):
    p = _spawn(tmp_path, monkeypatch, 1.5, "BAAI/bge-m3")
    t = time.time()
    with client.sie_lock("docling"):
        assert time.time() - t > 0.8
    p.join()
    p = _spawn(tmp_path, monkeypatch, 1.5, "openai/whisper-large-v3-turbo")
    t = time.time()
    with client.sie_lock("BAAI/bge-m3"):
        assert time.time() - t > 0.8
    p.join()


def test_exclusive_is_reentrant_and_times_out(tmp_path, monkeypatch):
    monkeypatch.setattr(client, "LOCK_PATH", tmp_path / "l.lock")
    with client.exclusive(), client.sie_lock("openai/whisper-large-v3-turbo"):
        pass
    p = _spawn(tmp_path, monkeypatch, 3, "docling")
    with pytest.raises(TimeoutError), client.sie_lock("docling", timeout_s=1):
        pass
    p.join()


def test_usage_lines_carry_run_tags_and_cache_flag(tmp_path, monkeypatch):
    import json

    monkeypatch.setattr(client, "USAGE_PATH", tmp_path / "u.jsonl")
    monkeypatch.setenv("MOLBHAV_RUN_ID", "run-7")
    monkeypatch.setenv("MOLBHAV_SCENARIO", "demo1")
    client.log_cache_hit("extract", "openai/whisper-large-v3-turbo", "voice", "abcd" * 16)
    rec = json.loads((tmp_path / "u.jsonl").read_text())
    assert rec["run_id"] == "run-7" and rec["scenario"] == "demo1"
    assert rec["cached"] is True and rec["model"].startswith("openai/whisper")
    assert rec["call"] == "extract" and rec["est_cost_usd"] == 0.0


def _fake_memory(monkeypatch, used_gb):
    state = {"used": used_gb, "restarts": 0}
    monkeypatch.setattr(client, "is_resident", lambda model: False)  # tests override when resident
    monkeypatch.setattr(
        client, "server_memory", lambda: (state["used"] * client.GB, 14 * client.GB)
    )

    def restart():
        state["restarts"] += 1
        state["used"] = 0.5

    monkeypatch.setattr(client, "restart_server", restart)
    return state


def test_heavy_call_that_does_not_fit_unloads_everything_first(monkeypatch):
    st = _fake_memory(monkeypatch, 11.6)  # the four light models resident
    with client.sie_lock("PaddlePaddle/PaddleOCR-VL-1.5:transformers"):
        pass
    assert st["restarts"] == 1


def test_call_that_fits_does_not_restart(monkeypatch):
    st = _fake_memory(monkeypatch, 2.0)
    with client.sie_lock("openai/whisper-large-v3-turbo"):
        pass
    assert st["restarts"] == 0


def test_light_model_that_is_not_resident_and_does_not_fit_unloads_first(monkeypatch):
    st = _fake_memory(monkeypatch, 11.0)
    monkeypatch.setattr(client, "is_resident", lambda model: False)
    with client.sie_lock("BAAI/bge-m3"):
        pass
    assert st["restarts"] == 1


def test_resident_model_needs_no_new_memory_and_stays_shared(monkeypatch):
    st = _fake_memory(monkeypatch, 11.6)  # full, but bge-m3 is already loaded
    monkeypatch.setattr(client, "is_resident", lambda model: True)
    with client.sie_lock("BAAI/bge-m3"):
        pass
    assert st["restarts"] == 0


def test_loading_a_model_is_exclusive_but_resident_calls_share(tmp_path, monkeypatch):
    # a process holds the lock shared (a call to a resident model)
    p = _spawn(tmp_path, monkeypatch, 1.5, "BAAI/bge-m3")
    t = time.time()
    monkeypatch.setattr(
        client, "is_resident", lambda model: model != "knowledgator/gliclass-multilang-ultra"
    )
    with client.sie_lock("BAAI/bge-reranker-v2-m3"):  # resident: no wait
        assert time.time() - t < 0.5
    with client.sie_lock("knowledgator/gliclass-multilang-ultra"):  # a load: waits for the holder
        assert time.time() - t > 0.8
    p.join()


def test_stale_belief_cannot_skip_the_check_after_another_process_restarted(monkeypatch):
    """Two processes: B restarted the server for whisper, so A's models are gone. A asks the server,
    finds the model not resident, takes the lock exclusively and re-checks the memory."""
    st = _fake_memory(monkeypatch, 10.5)  # whisper resident
    state = {"resident": False}
    monkeypatch.setattr(client, "is_resident", lambda model: state["resident"])
    with client.sie_lock("knowledgator/gliclass-multilang-ultra"):
        pass
    assert st["restarts"] == 1  # it did not load on top of whisper


def test_recheck_inside_the_lock_skips_a_load_another_process_just_did(monkeypatch):
    st = _fake_memory(monkeypatch, 11.6)
    answers = iter([False, True])  # not resident before the wait, resident when the lock is ours
    monkeypatch.setattr(client, "is_resident", lambda model: next(answers))
    with client.sie_lock("BAAI/bge-m3"):
        pass
    assert st["restarts"] == 0


def test_refuses_when_it_cannot_fit_even_when_empty(monkeypatch):
    _fake_memory(monkeypatch, 11.6)
    monkeypatch.setattr(client, "restart_server", lambda: None)  # memory stays high
    with pytest.raises(client.ServerMemoryError), client.sie_lock("openai/whisper-large-v3-turbo"):
        pass


def test_batch_hold_still_makes_room_per_model(monkeypatch):
    st = _fake_memory(monkeypatch, 10.5)  # e.g. whisper resident during a fill pass
    with client.exclusive(), client.sie_lock("PaddlePaddle/PaddleOCR-VL-1.5:transformers"):
        pass
    assert st["restarts"] == 1


def test_restart_retries_then_raises_a_clear_error(monkeypatch):
    runs = []
    monkeypatch.setattr(
        client.subprocess,
        "run",
        lambda *a, **k: runs.append(a[0]) or type("R", (), {"stdout": "running/unhealthy"})(),
    )
    monkeypatch.setattr(client, "wait_ready", lambda *a, **k: False)
    with pytest.raises(client.ServerNotReady, match="did not answer"):
        client.REAL_RESTART(wait_s=0.1, tries=3)
    assert len([r for r in runs if r[1] == "restart"]) == 3


def test_restart_stops_at_the_first_attempt_that_becomes_ready(monkeypatch):
    runs, ready = [], iter([False, True])
    monkeypatch.setattr(client.subprocess, "run", lambda *a, **k: runs.append(a[0]))
    monkeypatch.setattr(client, "wait_ready", lambda *a, **k: next(ready))
    client.REAL_RESTART(wait_s=0.1, tries=3)
    assert len(runs) == 2


def test_dropped_connection_waits_for_readiness_and_retries(monkeypatch):
    import httpx

    s = client.Sie.__new__(client.Sie)
    calls = []

    def flaky(*a, **k):
        calls.append(1)
        if len(calls) == 1:
            raise httpx.ConnectError("connection refused")
        return "ok"

    monkeypatch.setattr(client, "wait_ready", lambda *a, **k: True)
    monkeypatch.setattr(client.time, "sleep", lambda *_: None)
    assert s._retry(flaky) == "ok" and len(calls) == 2


def test_watchdog_restarts_a_hung_server_once(monkeypatch):
    restarts = []
    monkeypatch.setattr(client, "restart_server", lambda: restarts.append(1))
    monkeypatch.setattr(client, "healthy", lambda *a, **k: False)
    monkeypatch.setattr(client, "WATCH_EVERY_S", 0.0)
    monkeypatch.setattr(client, "HANG_AFTER_S", 0.0)
    monkeypatch.setattr(client, "_inflight", 1)
    client._watchdog(max_loops=3)
    assert len(restarts) >= 1


def test_watchdog_leaves_an_idle_or_healthy_server_alone(monkeypatch):
    restarts = []
    monkeypatch.setattr(client, "restart_server", lambda: restarts.append(1))
    monkeypatch.setattr(client, "WATCH_EVERY_S", 0.0)
    monkeypatch.setattr(client, "HANG_AFTER_S", 0.0)
    monkeypatch.setattr(client, "healthy", lambda *a, **k: False)
    monkeypatch.setattr(client, "_inflight", 0)  # idle: nothing is waiting on the server
    client._watchdog(max_loops=3)
    monkeypatch.setattr(client, "healthy", lambda *a, **k: True)
    monkeypatch.setattr(client, "_inflight", 1)
    client._watchdog(max_loops=3)
    assert restarts == []


def test_gliclass_ultra_is_budgeted_at_its_measured_size(monkeypatch):
    st = _fake_memory(monkeypatch, 8.0)  # 8 + 3 (default) + 1.5 would fit; 8 + 5.5 + 1.5 does not
    with client.sie_lock("knowledgator/gliclass-multilang-ultra"):
        pass
    assert st["restarts"] == 1
