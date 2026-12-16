import pytest


@pytest.fixture(autouse=True)
def _no_real_public_address(tmp_path, monkeypatch):
    """The real .env holds the judges' fixed address: no test reads it (it would end up in an assertion message)."""
    from molbhav.ui import console

    monkeypatch.setattr(console, "DOTENV", tmp_path / "no.env")


def pytest_configure(config):
    config.addinivalue_line("markers", "integration: needs a local Chrome (headless); skipped when there is none")
