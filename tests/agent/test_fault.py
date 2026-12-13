"""FA23: an outage degrades visibly and nothing is left stuck."""

import pytest

from molbhav.agent import fault
from molbhav.agent.llm import Reply
from molbhav.contracts import InboundMessage


class OK:
    def __init__(self, tag):
        self.tag = tag

    def complete(self, system, messages, images=None):
        return Reply(self.tag, 1, 1)


class Boom:
    def complete(self, system, messages, images=None):
        raise TimeoutError("api timeout")


def test_the_api_falls_back_down_the_chain_and_says_so_once(monkeypatch):
    seen = []
    fb = fault.FallbackBackend([Boom(), OK("cli")], on_fallback=lambda c, d: seen.append(c))
    assert fb.complete("s", []).text == "cli" and seen == ["api_fallback"]
    monkeypatch.setenv("MOLBHAV_FAULT", "api_down")  # the rehearsal switch: the first route fails even though it is fine
    fb = fault.FallbackBackend([OK("api"), OK("gemma")], on_fallback=lambda c, d: seen.append(c))
    assert fb.complete("s", []).text == "gemma"
    monkeypatch.delenv("MOLBHAV_FAULT")
    with pytest.raises(TimeoutError):  # nothing left: the error reaches the caller, which asks or holds
        fault.FallbackBackend([Boom()]).complete("s", [])


def test_a_guard_that_cannot_answer_falls_back_to_the_rules(monkeypatch):
    seen = []
    g = fault.hardened_guard(lambda t, lang, **kw: ("m", "pass", 0.0), lambda c, d: seen.append(c))
    assert g("hello", "en")[1] == "pass"
    monkeypatch.setenv("MOLBHAV_FAULT", "serverless_down")
    assert g("hello", "en")[1] == "pass" and seen == ["guard_down"]
    assert g("please send your OTP", "en")[1] == "block"


def test_a_matcher_that_is_down_returns_unmatched_not_a_guess(monkeypatch):
    class M:
        def match(self, raw, cat):
            raise ConnectionError("container down")

    seen = []
    r = fault.HardenedMatcher(M(), lambda c, d: seen.append(c)).match("12 mm", {})
    assert r.sku is None and seen == ["match_down"]


def test_intent_and_reads_fail_soft(monkeypatch):
    class I:
        def tag_intent(self, m, negotiating):
            m.intent = "quote"
            return m

        def read_text(self, m):
            return m

    seen = []
    h = fault.HardenedIntake(I(), lambda c, d: seen.append(c))
    voice = InboundMessage("m", "t", "s", "ts", "voice", raw_path="/x.ogg")
    assert h.tag_intent(InboundMessage("m", "t", "s", "ts", "text", text="x"), True).intent == "quote"
    monkeypatch.setenv("MOLBHAV_FAULT", "serverless_down")
    assert h.tag_intent(InboundMessage("m", "t", "s", "ts", "text", text="x"), True).intent == "other"
    with pytest.raises(fault.FaultInjected):
        h.read_text(voice)
    assert h.read_text(InboundMessage("m", "t", "s", "ts", "text", text="x")).text == "x"  # text needs no Serverless
    assert seen == ["intent_down", "read_down"]
    monkeypatch.setenv("MOLBHAV_FAULT", "unreadable_upload")
    with pytest.raises(fault.FaultInjected):
        h.read_text(voice)


def test_a_failed_turn_hands_the_supplier_to_the_owner_with_one_notice(tmp_path):
    from test_live_session import _bare_session

    s = _bare_session(tmp_path, "f1")
    th = next(iter(s.state.threads.values()))
    m = InboundMessage("f1-m1", th.thread_id, th.supplier_id, "ts", "text", text="rate 60000")

    def boom(msg):
        raise RuntimeError("everything is down")

    s._guard(boom, m)
    s._guard(boom, m)
    ev = s.store.events_since(0)
    assert th.status == "handed_to_owner"
    assert len([e for e in ev if e["kind"] == "notice" and e["body"]["code"] == "turn_failed"]) == 1  # once
    assert any(e["kind"] == "owner_question" and e["thread_id"] == th.thread_id for e in ev)
