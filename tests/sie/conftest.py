import pytest

from molbhav.sie import client


@pytest.fixture(autouse=True)
def _no_real_server(monkeypatch, tmp_path):
    """Tests never inspect or restart the real SIE container; memory admission sees 'unreadable'."""
    monkeypatch.setattr(client, "server_memory", lambda: None)
    client.REAL_RESTART = getattr(client, "REAL_RESTART", client.restart_server)
    monkeypatch.setattr(client, "restart_server", lambda *a, **k: pytest.fail("unexpected restart"))
    monkeypatch.setattr(client, "LOCK_PATH", tmp_path / "lock")
    monkeypatch.setattr(client, "RESTART_STAMP", tmp_path / "last-restart")  # never the real restart clock
    monkeypatch.setattr(client, "_watchdog_started", True)  # no background thread in tests
    monkeypatch.setattr(client, "is_resident", lambda model: True)  # tests choose when it is not


@pytest.fixture(autouse=True)
def _lock_dir(monkeypatch, tmp_path):
    monkeypatch.setenv("MOLBHAV_LOCK_DIR", str(tmp_path / "locks"))
    monkeypatch.delenv("MOLBHAV_SIE_MODE", raising=False)


@pytest.fixture(autouse=True)
def _ask_retrieval_only(monkeypatch):
    monkeypatch.setenv("MOLBHAV_ASK_FACTS", "off")
    monkeypatch.setenv("MOLBHAV_ASK_SEMANTIC", "off")  # unit tests of the retrieval answer; ask_facts has its own


@pytest.fixture(autouse=True)
def _restore_live_env():
    """live.start() sets MOLBHAV_INTENT_MODEL / MOLBHAV_GUARD_MODEL with setdefault and leaves them; put the environment back."""
    import os

    keep = {k: os.environ.get(k) for k in ("MOLBHAV_INTENT_MODEL", "MOLBHAV_GUARD_MODEL", "MOLBHAV_SIE_MODE")}
    yield
    for k, v in keep.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v
