import pytest


@pytest.fixture(autouse=True)
def _short_run_time(monkeypatch, request):
    """A session now waits while an owner question is open, up to run_s (900 s): a test that leaves one open
    must end at the run-time limit in seconds, not minutes."""
    if request.node.name == "test_defaults_reproduce_the_measured_limits":
        return
    from molbhav.agent.live import settings

    monkeypatch.setitem(settings.DEFAULTS, "run_s", 25)


@pytest.fixture(autouse=True)
def _no_real_llm_calls(monkeypatch):
    """No agent test may reach a real model (SIE Serverless, the metered client): chat_text raises ChatUnavailable.
    A test that mocks chat_text itself patches after this fixture and wins."""
    import importlib

    from molbhav.sie import llm

    def _unavailable(*a, **kw):
        raise llm.ChatUnavailable("no real model calls in tests/agent")

    monkeypatch.setattr(llm, "chat_text", _unavailable)
    for mod in ("molbhav.intake.gemma_extract", "molbhav.intake.turn_combined"):  # these bind the name at import
        m = importlib.import_module(mod)
        if hasattr(m, "chat_text"):
            monkeypatch.setattr(m, "chat_text", _unavailable)
