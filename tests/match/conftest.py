import pytest


@pytest.fixture(autouse=True)
def _no_embed_cache(monkeypatch):
    """Tests use tiny fake catalogues; keep them out of the real embedding cache."""
    monkeypatch.setenv("MOLBHAV_EMBED_CACHE", "off")


@pytest.fixture(autouse=True)
def _skip_real_reads_during_live_sessions(monkeypatch):
    from molbhav.sie import testing

    testing.skip_instead_of_yielding(monkeypatch)
