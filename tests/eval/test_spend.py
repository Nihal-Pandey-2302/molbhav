import pytest

from molbhav.eval import spend


def test_cost_rates():
    assert spend.cost_usd("claude-sonnet-5-5", 1_000_000, 1_000_000) == 12.0
    assert spend.cost_usd("claude-opus-5-5", 500_000, 100_000, cache_read=1_000_000) == 4.2
    assert spend.cost_usd("claude-cli", 10**9, 10**9) == 0.0
    with pytest.raises(KeyError):
        spend.cost_usd("gpt-x", 1, 1)


def test_record_and_status(tmp_path):
    led = tmp_path / "s.jsonl"
    spend.record("r1", "claude-haiku-5-5", 1_000_000, 0, label="sim:S1", ledger=led)
    spend.record("r1", "claude-cli", 5, 5, label="agent:S1", ledger=led)
    spend.record_sie("r1", "Qwen/Qwen3Guard-Gen-0.6B", 0.5, 3, ledger=led)
    assert spend.total(led, "llm") == pytest.approx(0.10)
    assert spend.total(led, "sie") == 0.5
    s = spend.status(led)
    assert s["by_label"]["sim"] == pytest.approx(0.10) and s["by_model"]["claude-cli"] == 0


def test_check_refuses_over_cap(tmp_path):
    led = tmp_path / "s.jsonl"
    spend.record("r", "claude-opus-5-5", 20_000_000, 5_000_000, ledger=led)  # 80 + 100 = 180
    with pytest.raises(spend.BudgetExceeded):
        spend.check("claude-haiku-5-5", est_in=1_000_000, ledger=led)
    with pytest.raises(spend.BudgetExceeded):
        spend.check_run(10, 0.5, ledger=led)
    assert spend.check("claude-cli", 10**9, ledger=led) == 0.0


def test_sie_stop(tmp_path, monkeypatch):
    monkeypatch.setattr(
        spend, "SIE_STOP_USD", 10.0
    )  # the stop is env-driven (default 60); pin it for the test
    led = tmp_path / "s.jsonl"
    spend.record_sie("r", "m", 9.99, ledger=led)
    assert not spend.sie_stop_reached(led)
    spend.record_sie("r", "m", 0.01, ledger=led)
    assert spend.sie_stop_reached(led)


def test_sie_stop_default_is_60():
    import os

    if "SIE_STOP_USD" not in os.environ:
        assert spend.SIE_STOP_USD == 60.0


def test_usage_object(tmp_path):
    led = tmp_path / "s.jsonl"

    class U:
        input_tokens = 1000
        output_tokens = 100
        cache_read_input_tokens = 5000
        cache_creation_input_tokens = None

    usd = spend.usage_record("r", "claude-sonnet-5-5", U(), ledger=led)
    assert usd == pytest.approx((1000 * 2 + 100 * 10 + 5000 * 0.1) / 1e6)


def test_live_sessions_count_against_the_cap_without_touching_the_main_ledger(
    tmp_path, monkeypatch
):
    main = tmp_path / "bench-spend.jsonl"
    live = tmp_path / "live"
    (live / "sess1").mkdir(parents=True)
    monkeypatch.setenv("MOLBHAV_LIVE_DIR", str(live))
    monkeypatch.setattr(spend, "LEDGER", main)
    spend.record("measured", "claude-opus-5-5", 10_000_000, 0, ledger=main)  # $40
    spend.record(
        "live1", "claude-opus-5-5", 5_000_000, 1_000_000, ledger=live / "sess1" / "spend.jsonl"
    )  # $20+$20
    assert spend.total(stream="llm") == 80.0
    assert main.read_text().count("\n") == 1  # live spend never written to the committed file
    assert spend.alerts() == [60.0]
    with pytest.raises(spend.BudgetExceeded):
        spend.check_run(1, 101.0)


def test_extra_roots_are_found_and_identical_lines_counted_once(tmp_path, monkeypatch):
    from molbhav.eval import spend

    line = '{"model": "claude-sonnet-5-5", "run_id": "r", "stream": "llm", "ts": "t", "usd": 1.5}\n'
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    (tmp_path / "a" / "spend.jsonl").write_text(line)
    (tmp_path / "b" / "spend.jsonl").write_text(line + '{"not": "a spend line"}\n')
    monkeypatch.setattr(spend, "_extra_roots", lambda: [tmp_path])
    monkeypatch.setattr(spend, "LEDGER", tmp_path / "none.jsonl")
    assert spend.total(None, "llm") == 1.5


def test_check_is_fast_on_a_big_ledger_and_keeps_the_cap(tmp_path, monkeypatch):
    import json
    import time

    from molbhav.eval import spend

    monkeypatch.setenv("MOLBHAV_SPEND_TTL", "5")
    spend._CACHE.clear()
    led = tmp_path / "spend.jsonl"
    line = json.dumps(
        {"stream": "llm", "usd": 0.001, "model": "claude-sonnet-5-5", "run_id": "x", "label": "a"}
    )
    led.write_text((line + "\n") * 50_000)  # 50 USD
    assert (
        abs(spend.check("claude-sonnet-5-5", 10, 10, ledger=led, cap=180.0)) >= 0
    )  # primes the cache
    t0 = time.perf_counter()
    for _ in range(20):
        spend.check("claude-sonnet-5-5", 10, 10, ledger=led, cap=180.0)
    per_call = (time.perf_counter() - t0) / 20
    assert per_call < 0.005, per_call
    # this process's own appends count at once, inside the TTL window
    spend.record(
        "r", "claude-sonnet-5-5", 40_000_000, 0, ledger=led
    )  # 80 USD, over 50 + 80 > 100 cap
    with pytest.raises(spend.BudgetExceeded):
        spend.check("claude-sonnet-5-5", 10, 10, ledger=led, cap=100.0)
    # another process's write is seen once the TTL has passed
    spend._CACHE.clear()
    with led.open("a") as fh:
        fh.write(
            json.dumps({"stream": "llm", "usd": 100.0, "model": "m", "run_id": "o", "label": "b"})
            + "\n"
        )
    with pytest.raises(spend.BudgetExceeded):
        spend.check("claude-sonnet-5-5", 10, 10, ledger=led, cap=150.0)
