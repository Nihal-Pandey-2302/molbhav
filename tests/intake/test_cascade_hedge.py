import time

from molbhav.contracts import InboundMessage
from molbhav.intake import cascade


def _msg():
    return InboundMessage("h1", "t", "S01", "2026-12-14T10:00:00+05:30", "text", raw_text="TMT 12mm 58000 per tonne", text="TMT 12mm 58000 per tonne")


GOOD = [{"item_text": "TMT 12mm", "qty": 2, "qty_unit": "tonne", "rate": 58000, "rate_unit": "tonne"}]


def _patch(monkeypatch, gemma_delay, reasons):
    def fake_extract(text, **_kw):
        time.sleep(gemma_delay)
        return GOOD, []

    monkeypatch.setattr("molbhav.intake.gemma_extract.extract_text", fake_extract)
    monkeypatch.setattr(cascade, "trust_reasons", lambda *a, **k: reasons)
    monkeypatch.setattr(cascade, "extract_quotes", lambda *a, **k: [])
    calls = []
    monkeypatch.setattr("molbhav.sie.llm.log_call", lambda *a, **k: calls.append((a, k)))
    return calls


def _reader(frontier_delay=0.0):
    def frontier(msg):
        time.sleep(frontier_delay)
        return [{"item_text": "frontier"}]

    frontier.model = "claude-test"
    return cascade.make_cascade_reader(frontier, catalogue=[])


def test_fast_gemma_that_passes_never_starts_the_frontier(monkeypatch):
    calls = _patch(monkeypatch, 0.0, [])
    monkeypatch.setattr(cascade, "HEDGE_S", 0.5)
    r = _reader()
    assert r(_msg()) == GOOD and r.last["answered_by"] == "gemma" and not r.last["hedged"]
    assert calls[0][0][1].startswith("google/gemma") and calls[0][1]["step"] == "cascade"


def test_slow_gemma_loses_to_the_frontier_which_answers_first(monkeypatch):
    calls = _patch(monkeypatch, 1.5, [])
    monkeypatch.setattr(cascade, "HEDGE_S", 0.1)
    r = _reader(0.2)
    t = time.time()
    assert r(_msg()) == [{"item_text": "frontier"}] and time.time() - t < 1.2
    assert r.last["answered_by"] == "frontier" and r.last["hedged"] and calls[0][0][1] == "claude-test"


def test_slow_gemma_that_finishes_first_and_passes_wins(monkeypatch):
    _patch(monkeypatch, 0.3, [])
    monkeypatch.setattr(cascade, "HEDGE_S", 0.1)
    r = _reader(1.0)
    assert r(_msg()) == GOOD and r.last["answered_by"] == "gemma" and r.last["hedged"]


def test_gemma_that_fails_the_checks_uses_the_frontier(monkeypatch):
    _patch(monkeypatch, 0.0, ["rate_not_in_text"])
    monkeypatch.setattr(cascade, "HEDGE_S", 0.5)
    r = _reader()
    assert r(_msg())[0]["item_text"] == "frontier" and r.last["reasons"] == ["rate_not_in_text"]


def test_a_typeerror_from_the_extract_callable_is_an_error_not_an_ordinary_escalation(monkeypatch, caplog):
    def bad(text, **kw):
        raise TypeError("unexpected keyword argument 'kind'")

    _patch(monkeypatch, 0.0, [])
    monkeypatch.setattr("molbhav.intake.gemma_extract.extract_text", bad)
    monkeypatch.setattr(cascade, "HEDGE_S", 0.5)
    cascade._WARNED.clear()
    r = _reader()
    with caplog.at_level("WARNING"):
        out = r(_msg())
        r(_msg())
    assert out[0]["item_text"] == "frontier" and r.last["reasons"] == ["error:TypeError"]
    assert sum("Gemma read raised TypeError" in m for m in caplog.messages) == 1  # once per process and type
