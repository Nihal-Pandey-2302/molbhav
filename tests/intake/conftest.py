import pytest


@pytest.fixture(autouse=True)
def _no_read_cache(monkeypatch):
    """Tests use tiny fake files; never let them read or write the real read cache."""
    monkeypatch.setenv("MOLBHAV_READ_CACHE", "off")
