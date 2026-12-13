"""Gemma intent route: used when MOLBHAV_INTENT_MODEL is set, local gliclass on any failure, one usage line per call."""

import json

import pytest

from molbhav.intake import intent as it
from molbhav.sie import llm


class FakeSie:
    def extract(self, model, text, labels):
        return {"classifications": [{"label": list(labels)[1], "score": 0.9}]}


@pytest.fixture(autouse=True)
def usage(tmp_path, monkeypatch):
    p = tmp_path / "usage.jsonl"
    monkeypatch.setenv("SIE_USAGE_PATH", str(p))
    monkeypatch.setenv("MOLBHAV_INTENT_MODEL", "serverless-chat")
    return p


def lines(p):
    return [json.loads(x) for x in p.read_text().splitlines()] if p.exists() else []


def test_gemma_answer_used_and_logged(monkeypatch, usage):
    def fake(prompt, **kw):
        assert kw["deadline_s"] == 3.0
        llm.log_call(kw["call"], llm.GEMMA, 0, "gemma-4-31B-it via SIE Serverless", credits=5)
        return "Counter."

    monkeypatch.setattr(llm, "chat_text", fake)
    assert it.classify_intent("55 me de dunga", FakeSie(), negotiating=True) == ("counter", 1.0)
    (rec,) = lines(usage)
    assert rec["reader"] == "gemma-4-31B-it via SIE Serverless" and rec["credits_debited"] == 5


def test_failure_falls_back_to_gliclass_and_says_why(monkeypatch, usage):
    def boom(prompt, **kw):
        raise llm.ChatUnavailable("timeout 3s")

    monkeypatch.setattr(llm, "chat_text", boom)
    _intent, score = it.classify_intent("rate 55", FakeSie(), negotiating=False)
    assert score == 0.9  # the gliclass answer
    (rec,) = lines(usage)
    assert rec["reader"] == "GLiClass local (fallback)" and rec["fallback"] == "timeout 3s"


def test_unset_means_gliclass_only(monkeypatch, usage):
    monkeypatch.delenv("MOLBHAV_INTENT_MODEL")
    monkeypatch.setattr(llm, "chat_text", lambda *a, **k: pytest.fail("chat must not be called"))
    assert it.classify_intent("rate 55", FakeSie())[1] == 0.9
    assert lines(usage) == []


def test_live_start_defaults_intent_to_gemma(monkeypatch):
    from molbhav.sie import live

    monkeypatch.delenv("MOLBHAV_INTENT_MODEL")
    monkeypatch.setenv("MOLBHAV_GUARD_MODEL", "x")  # so monkeypatch restores it to unset after live.start() setdefaults it
    monkeypatch.delenv("MOLBHAV_GUARD_MODEL")
    monkeypatch.setenv("MOLBHAV_SIE_MODE", "live")
    monkeypatch.setenv("SIE_API_KEY", "x")
    monkeypatch.setattr(live, "keep_warm", lambda s: {})
    monkeypatch.setattr(live, "Sie", lambda *a, **k: object())
    info = live.start()
    assert info["intent_model"] == "serverless-chat"
    monkeypatch.setenv("MOLBHAV_INTENT_MODEL", "x/y")
    assert live.start()["intent_model"] == "x/y"


def test_guard_switch_is_separate_and_falls_back(monkeypatch, usage):
    from molbhav.sie import guard as g

    monkeypatch.delenv("MOLBHAV_GUARD_MODEL", raising=False)
    monkeypatch.setenv("MOLBHAV_SCREEN_MODEL", "serverless-chat")  # the screen switch must not turn the guard on
    monkeypatch.setattr(llm, "chat_text", lambda *a, **k: pytest.fail("chat must not be called"))
    assert g.guard("Rate 55 per kg, delivery Friday", client=FakeSie())[1] == g.LOCAL_MODEL

    monkeypatch.setenv("MOLBHAV_GUARD_MODEL", "serverless-chat")
    monkeypatch.setattr(llm, "chat_text", lambda *a, **k: "threat")
    assert g.guard("pay or else", client=FakeSie())[0] == "block"
    monkeypatch.setattr(llm, "chat_text", lambda *a, **k: "none")
    assert g.guard("Rate 55 per kg", client=FakeSie())[0] == "pass"

    def boom(*a, **k):
        raise llm.ChatUnavailable("timeout 3s")

    monkeypatch.setattr(llm, "chat_text", boom)
    assert g.guard("Rate 55 per kg", client=FakeSie())[1] == g.LOCAL_MODEL
    rec = lines(usage)[-1]
    assert rec["reader"] == "GLiClass local (fallback)" and rec["fallback"] == "timeout 3s"


def test_live_start_sets_guard_not_screen(monkeypatch):
    from molbhav.sie import live

    for v in ("MOLBHAV_INTENT_MODEL", "MOLBHAV_GUARD_MODEL", "MOLBHAV_SCREEN_MODEL"):
        monkeypatch.setenv(v, "x")  # so monkeypatch restores each to unset after live.start() setdefaults them
        monkeypatch.delenv(v)
    monkeypatch.setenv("MOLBHAV_SIE_MODE", "live")
    monkeypatch.setenv("SIE_API_KEY", "x")
    monkeypatch.setattr(live, "keep_warm", lambda s: {})
    monkeypatch.setattr(live, "Sie", lambda *a, **k: object())
    info = live.start()
    assert info["guard_model"] == "serverless-chat"
    import os

    assert "MOLBHAV_SCREEN_MODEL" not in os.environ
