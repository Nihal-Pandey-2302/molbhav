import pytest

from molbhav.sie import client


@pytest.fixture(autouse=True)
def _no_real_server(monkeypatch, tmp_path):
    """Tests never inspect or restart the real SIE container; memory admission sees 'unreadable'."""
    monkeypatch.setattr(client, "server_memory", lambda: None)
    monkeypatch.setattr(client, "restart_server", lambda *a, **k: pytest.fail("unexpected restart"))
    monkeypatch.setattr(client, "LOCK_PATH", tmp_path / "lock")
    client._last_used.clear()
