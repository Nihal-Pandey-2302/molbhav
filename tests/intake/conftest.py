import pytest


@pytest.fixture(autouse=True)
def _no_read_cache(monkeypatch):
    """Tests use tiny fake files; never let them read or write the real read cache."""
    monkeypatch.setenv("MOLBHAV_READ_CACHE", "off")


@pytest.fixture(autouse=True)
def _skip_real_reads_during_live_sessions(monkeypatch):
    from molbhav.sie import testing

    testing.skip_instead_of_yielding(monkeypatch)
