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
