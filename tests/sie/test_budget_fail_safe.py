import pytest

from molbhav.sie import serverless as sl
from molbhav.sie.guard import SAFE, guard


class Fake:
    def extract(self, model, text, labels=None, **kw):
        return {"classifications": [{"label": SAFE, "score": 0.9}]}


@pytest.fixture
def broken_spend(monkeypatch):
    from molbhav.eval import spend

    def boom(*a, **k):
        raise KeyError("stream")  # the FW22 failure: a ledger row without the field

    monkeypatch.setattr(spend, "total", boom)
    monkeypatch.setattr(sl, "_budget_warned", False)


def test_budget_ok_never_raises_and_does_not_spend(broken_spend):
    assert sl.budget_ok() is False


def test_guard_falls_back_to_gliclass_when_the_ledger_is_broken(broken_spend, monkeypatch):
    monkeypatch.setenv("MOLBHAV_GUARD_MODEL", "serverless-chat")
    monkeypatch.setenv("SIE_API_KEY", "x")
    verdict = guard("Rate 55 per kg, delivery Friday", "en", Fake())
    assert verdict[0] == "pass" and "gliclass" in verdict[1]  # the local classifier answered, the session did not die


def test_chat_text_turns_any_error_into_chat_unavailable(monkeypatch):
    from molbhav.sie import llm

    monkeypatch.setattr(llm, "_chat_text", lambda *a, **k: (_ for _ in ()).throw(KeyError("choices")))
    with pytest.raises(llm.ChatUnavailable):
        llm.chat_text("hi")


def test_record_swallows_a_ledger_error(monkeypatch):
    from molbhav.eval import spend

    monkeypatch.setattr(spend, "record_sie", lambda *a, **k: (_ for _ in ()).throw(ValueError("bad row")))
    sl.record("run", "m", 0.1)  # must not raise


def test_spent_total_is_cached_between_calls_and_counts_what_this_process_recorded(monkeypatch):
    from molbhav.eval import spend
    from molbhav.sie import serverless as sl

    reads = []
    monkeypatch.setattr(spend, "total", lambda stream=None, **k: reads.append(1) or 1.0)
    monkeypatch.setattr(spend, "record_sie", lambda *a, **k: None)
    assert sl.spent_usd() == 1.0 and sl.spent_usd() == 1.0 and len(reads) == 1
    sl.record("r", "m", 0.25)
    assert sl.spent_usd() == 1.25 and len(reads) == 1
