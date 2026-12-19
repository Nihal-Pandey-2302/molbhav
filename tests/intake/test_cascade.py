import urllib.request

import pytest

from molbhav.contracts import InboundMessage
from molbhav.intake import cascade as C
from molbhav.sie import client as _client


def _sie_up() -> bool:
    try:
        urllib.request.urlopen(_client.base_url() + "/healthz", timeout=1)
        return True
    except Exception:  # noqa: BLE001  any failure means not reachable
        return False


def msg(text, kind="text"):
    return InboundMessage(
        "m", "t", "S01", "2026-12-02T10:00:00+05:30", kind, raw_text=text, text=text
    )


def run(text, kind="text"):
    return C.cascade(msg(text, kind), [], index=None) if False else C.cascade(msg(text, kind), [])


def test_a_plain_quote_is_handled_by_sie():
    r = run("Bhaiya 12mm saria ka rate 55,800 per ton + GST. Delivery free. 15 din credit.")
    assert not r.escalate and r.lines[0].rate == 55800, r.reasons


def test_an_extra_price_the_rules_did_not_explain_escalates():
    r = run("12mm saria ka rate 55,800 per ton hai, aur 16mm ka rate 54,900 per ton hai")
    assert r.escalate and "unaccounted" in r.reasons


@pytest.mark.integration
@pytest.mark.skipif(not _sie_up(), reason="needs a reachable SIE server (the matcher runs on it)")
def test_no_rate_or_no_lines_escalates():
    assert run("Namaste bhaiya, kaise hain").reasons == ["no_lines"]
    assert (
        "missing_rate" in run("12 mm saria Fe500D ke liye ek quote bhejta hoon").reasons
        or run("12 mm saria Fe500D ke liye ek quote bhejta hoon").escalate
    )


def test_long_text_escalates():
    r = run("Rate 55,800 per ton. " + "Terms and conditions apply. " * 60)
    assert "long_text" in r.reasons


def test_fuzzy_number_word_in_a_voice_note_escalates():
    r = run("सिमेंट सरेट चाशे वीस रुपई बैग आहे", kind="voice")  # voice always escalates
    assert r.escalate and (
        "fuzzy" in r.reasons or "no_lines" in r.reasons or "missing_rate" in r.reasons
    )


def test_setting_defaults_to_off(monkeypatch):
    monkeypatch.delenv("MOLBHAV_CASCADE", raising=False)
    assert not C.cascade_enabled()
    monkeypatch.setenv("MOLBHAV_CASCADE", "on")
    assert C.cascade_enabled()
