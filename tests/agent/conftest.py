import pytest


@pytest.fixture(autouse=True)
def _short_run_time(monkeypatch, request):
    """A session now waits while an owner question is open, up to run_s (900 s): a test that leaves one open
    must end at the run-time limit in seconds, not minutes."""
    if request.node.name == "test_defaults_reproduce_the_measured_limits":
        return
    from molbhav.agent.live import settings

    monkeypatch.setitem(settings.DEFAULTS, "run_s", 25)
