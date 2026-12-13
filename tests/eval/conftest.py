import pytest


@pytest.fixture(autouse=True)
def _no_real_live_dir(tmp_path, monkeypatch):
    """Tests never read the user's real live-session ledgers."""
    monkeypatch.setenv("MOLBHAV_LIVE_DIR", str(tmp_path / "live-none"))
    monkeypatch.setenv("MOLBHAV_SPEND_EXTRA", "off")
