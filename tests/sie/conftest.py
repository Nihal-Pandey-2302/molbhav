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
def _clean_live_env(monkeypatch):
    """An earlier test in another directory can leave MOLBHAV_SIE_MODE=live or the guard/intent switches in os.environ (set
    directly, or by live.start()'s setdefault). Every test here starts without them and puts the environment back after."""
    for k in ("MOLBHAV_SIE_MODE", "MOLBHAV_INTENT_MODEL", "MOLBHAV_GUARD_MODEL", "MOLBHAV_SCREEN_MODEL"):
        monkeypatch.setenv(k, "x")  # so monkeypatch restores the original (or unset) value afterwards
        monkeypatch.delenv(k)


@pytest.fixture(autouse=True)
def _reset_sie_process_state():
    """A live session registered by an earlier test (any directory) makes this process 'live' and the resident cache says
    'loaded': reset both before and after every test here."""
    from molbhav.sie import testing

    testing.reset()
    yield
    testing.reset()


@pytest.fixture(autouse=True)
def _skip_real_reads_during_live_sessions(monkeypatch):
    from molbhav.sie import testing

    testing.skip_instead_of_yielding(monkeypatch)


@pytest.fixture(autouse=True)
def _usage_to_tmp(monkeypatch, tmp_path):
    """Tests never write rows into the real bench/sie_usage.jsonl (the ledger the spend reports are read from)."""
    monkeypatch.setenv("SIE_USAGE_PATH", str(tmp_path / "sie_usage.jsonl"))
