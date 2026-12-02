import pytest


@pytest.fixture(autouse=True)
def _no_embed_cache(monkeypatch):
    """Tests use tiny fake catalogues; keep them out of the real embedding cache."""
    monkeypatch.setenv("MOLBHAV_EMBED_CACHE", "off")
