import pytest


@pytest.fixture(autouse=True)
def _no_embed_cache(monkeypatch):
    """Tests use tiny fake catalogues; keep them out of the real embedding cache."""
    monkeypatch.setenv("MOLBHAV_EMBED_CACHE", "off")


@pytest.fixture(autouse=True)
def _skip_real_reads_during_live_sessions(monkeypatch):
    from molbhav.sie import testing

    testing.skip_instead_of_yielding(monkeypatch)


@pytest.fixture(autouse=True)
def _usage_to_tmp(monkeypatch, tmp_path):
    """Tests never write rows into the real bench/sie_usage.jsonl (the ledger the spend reports are read from)."""
    monkeypatch.setenv("SIE_USAGE_PATH", str(tmp_path / "sie_usage.jsonl"))
