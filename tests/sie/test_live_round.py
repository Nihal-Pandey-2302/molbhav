"""Live round routing: reads go to Serverless in live mode, and the mock queue shows what the local lock would cost."""

from molbhav.sie import live_round
from molbhav.sie import serverless as sl


def test_live_mode_sends_every_read_to_serverless(monkeypatch):
    monkeypatch.setenv("MOLBHAV_SIE_MODE", "live")
    monkeypatch.setenv("SIE_SERVERLESS", "auto")
    monkeypatch.setattr(sl, "budget_ok", lambda: True)
    assert live_round.reads_route() == {"voice": "serverless", "photo": "serverless", "pdf": "serverless"}


def test_outside_live_mode_reads_queue_locally(monkeypatch):
    monkeypatch.setenv("MOLBHAV_SIE_MODE", "")
    monkeypatch.setenv("SIE_SERVERLESS", "auto")
    monkeypatch.setattr(sl, "live_mode", lambda: False)
    monkeypatch.setattr(sl, "budget_ok", lambda: True)
    assert set(live_round.reads_route().values()) == {"local"}
    assert any("routing is off" in p for p in live_round.check_routing())


def test_the_serverless_stop_puts_reads_back_on_the_local_queue(monkeypatch):
    monkeypatch.setenv("MOLBHAV_SIE_MODE", "live")
    monkeypatch.setattr(sl, "budget_ok", lambda: False)
    assert set(live_round.reads_route().values()) == {"local"}
    assert any("stop is reached" in p for p in live_round.check_routing())


def test_five_at_once_is_parallel_on_serverless_and_serial_locally():
    s = {k: {"serverless": [2.0], "local": [30.0]} for k in live_round.READ_MODELS}
    r = live_round.simulate(5, 50, s)
    assert r["serverless"]["p95"] == 2.0  # parallel: nobody waits for anybody
    assert r["local"]["max"] == 150.0 and r["local"]["p95"] == 150.0  # serial: the fifth read waits for four


def test_samples_read_uncached_calls_only(tmp_path):
    f = tmp_path / "u.jsonl"
    f.write_text(
        '{"call":"extract","model":"openai/whisper-large-v3-turbo","serverless":true,"latency_s":3.0,"ts":"2026-12-15"}\n'
        '{"call":"extract","model":"openai/whisper-large-v3-turbo","serverless":true,"latency_s":0.0,"cached":true,"ts":"2026-12-15"}\n'
        '{"call":"extract","model":"docling","serverless":false,"latency_s":40.0,"ts":"2026-12-15"}\nnot json\n'
    )
    s = live_round.samples(f)
    assert s["voice"]["serverless"] == [3.0] and s["pdf"]["local"] == [40.0]
