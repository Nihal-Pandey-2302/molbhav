import pytest


@pytest.fixture(autouse=True)
def _no_real_live_dir(tmp_path, monkeypatch):
    """Tests never read the user's real live-session ledgers."""
    monkeypatch.setenv("MOLBHAV_LIVE_DIR", str(tmp_path / "live-none"))
    monkeypatch.setenv("MOLBHAV_SPEND_EXTRA", "off")
    monkeypatch.setenv(
        "MOLBHAV_SPEND_TTL", "0"
    )  # tests re-read every time; the cache test sets its own
    from molbhav.eval import spend

    spend._CACHE.clear()


@pytest.fixture(autouse=True)
def _env_not_leaked():
    """An eval command run in-process must not change the process environment for the next test (a leaked
    MOLBHAV_WORLD=wide once made tests/sim load the wide world)."""
    import os

    keys = ("MOLBHAV_WORLD", "MOLBHAV_SIE_MODE")
    before = {k: os.environ.get(k) for k in keys}
    yield
    after = {k: os.environ.get(k) for k in keys}
    assert after == before, f"test leaked environment variables: {before} -> {after}"
