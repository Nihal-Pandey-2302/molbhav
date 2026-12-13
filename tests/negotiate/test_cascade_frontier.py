"""F3: SIE-first reading in front of the frontier model, and a record of who answered."""

from molbhav.contracts import InboundMessage
from molbhav.negotiate.frontier_intake import CascadeFrontier, FrontierIntake


class _Backend:
    def __init__(self):
        self.calls = 0

    def complete(self, system, messages, **kw):
        from types import SimpleNamespace

        self.calls += 1
        return SimpleNamespace(text='{"intent": "quote", "lines": [{"raw_item": "tmt 12", "rate": 55000, '
                                    '"rate_unit": "tonne"}]}', tokens_in=10, tokens_out=5)


def _msg(kind="text"):
    return InboundMessage("m1", "t1", "S01", "2026-12-14T10:00:00", kind, raw_text="tmt 12 55000 per tonne",
                          text="tmt 12 55000 per tonne")


def _cf(monkeypatch, by, reasons):
    b = _Backend()
    cf = CascadeFrontier(FrontierIntake(b, {}))

    def maker(frontier_reader, catalogue=None):
        def reader(msg):
            if by == "frontier":
                out = frontier_reader(msg)
            else:
                out = [{"raw_item": "tmt 12", "rate": 54000, "rate_unit": "tonne"}]
            reader.last = {"answered_by": by, "reasons": reasons, "dropped": []}
            return out
        return reader

    monkeypatch.setattr("molbhav.intake.cascade.make_cascade_reader", maker)
    return cf, b


def test_gemma_answers_without_a_frontier_call(monkeypatch):
    cf, b = _cf(monkeypatch, "gemma", [])
    lines = cf.extract_text(_msg(), "tmt 12 55000 per tonne")
    assert b.calls == 0 and lines[0].rate == 54000 and lines[0].extracted_by == "gemma_cascade"
    assert cf.last["m1"] == {"answered_by": "gemma", "reasons": []}


def test_a_doubt_escalates_to_the_frontier_and_says_why(monkeypatch):
    cf, b = _cf(monkeypatch, "frontier", ["missing_rate"])
    lines = cf.extract_text(_msg(), "tmt 12 55000 per tonne")
    assert b.calls == 1 and lines[0].rate == 55000 and lines[0].extracted_by == "frontier"
    assert cf.last["m1"] == {"answered_by": "frontier", "reasons": ["missing_rate"]}


def test_voice_and_photos_keep_the_frontier_path(monkeypatch):
    cf, b = _cf(monkeypatch, "gemma", [])
    cf.extract_text(_msg("voice"), "tmt 12 55000 per tonne")
    assert b.calls == 1 and cf.last["m1"]["answered_by"] == "frontier"


def test_a_failing_cascade_falls_back_to_the_frontier(monkeypatch):
    b = _Backend()
    cf = CascadeFrontier(FrontierIntake(b, {}))

    def boom(*a, **k):
        raise RuntimeError("serverless down")

    monkeypatch.setattr("molbhav.intake.cascade.make_cascade_reader", boom)
    lines = cf.extract_text(_msg(), "tmt 12 55000 per tonne")
    assert b.calls == 1 and lines[0].rate == 55000
    assert cf.last["m1"]["reasons"][0].startswith("cascade_error")
