"""FA46: a zero grounds only on its own field word; stated zeros in words are kept; a rules-vs-model disagreement on a money or
terms field is asked about; dropped values are logged."""
from typing import ClassVar

from molbhav.contracts import InboundMessage, QuoteLine
from molbhav.negotiate.grounded_intake import GroundedIntake, ground


def _q(**kw):
    return QuoteLine("q", "S", "item", **{"rate": 59250.0, "rate_unit": "tonne", **kw})


def test_a_zero_from_another_field_does_not_ground_advance():  # the S05 case
    t = "TMT 12 mm rate 59,250 per tonne. Payment 25% advance, baaki credit days 0 (delivery par)."
    q = _q(advance_pct=0, credit_days=0)
    assert ground(q, t) == ["advance_pct"] and q.credit_days == 0  # credit 0 is stated, advance 0 is not


def test_a_zero_stated_in_words_is_kept():
    t = "ACC cement 50 kg bag ₹440 प्रति bag. advance लागत नाही आणि credit days नाहीत."
    q = QuoteLine("q", "S", "cement", rate=440.0, rate_unit="bag", advance_pct=0, credit_days=0)
    assert ground(q, t) == []


def test_a_zero_with_no_zero_anywhere_is_dropped():
    q = _q(advance_pct=0, credit_days=0)
    assert set(ground(q, "rate 59,250 per tonne, 25% advance.")) == {"advance_pct", "credit_days"}


def test_a_number_grounds_only_against_its_own_field_word():
    q = _q(advance_pct=25.0)
    assert ground(q, "rate 59,250 per tonne, advance 25%") == []
    q = _q(advance_pct=25.0)
    assert ground(q, "rate 59,250 per tonne, 25 days credit, advance nahi") == ["advance_pct"]  # 25 is the credit


def test_dropped_values_are_kept_for_the_audit():
    q = _q(advance_pct=7.0)
    ground(q, "rate 59,250 per tonne")
    assert q.spans["_dropped_values"] == {"advance_pct": 7.0}


class _Frontier:
    combined = False
    cascade = False
    intents: ClassVar[dict] = {}
    last: ClassVar[dict] = {}
    tokens_in = tokens_out = 0

    def __init__(self, line):
        self.line = line

    def extract_text(self, m, text, **kw):
        return [self.line]


class _Sie:
    def __init__(self, line):
        self.line = line

    def read(self, m):
        return m

    def extract(self, m):
        return [self.line]


def _read(front, rules, text):
    gi = GroundedIntake(_Sie(rules), _Frontier(front))
    m = InboundMessage("m1", "t", "S", "2026-12-14T10:00:00", "text", raw_text=text, text=text)
    out = gi.extract(m)
    return out[0], gi.report["m1"]


def test_a_rules_vs_model_disagreement_on_terms_is_asked_not_won_by_the_model():
    text = "TMT 12 mm rate 59,250 per tonne. 25% advance, baaki credit days 0."
    front = QuoteLine("a", "S", "TMT 12 mm", rate=59250.0, rate_unit="tonne", advance_pct=0.0)
    rules = QuoteLine("b", "S", "TMT 12 mm", rate=59250.0, rate_unit="tonne", advance_pct=25.0)
    line, rep = _read(front, rules, text)
    assert line.advance_pct == 25.0  # the model's 0 has no evidence and is dropped; the rules reader's grounded 25 fills it
    assert "advance_pct" in str(rep["dropped_values"]) and "0.0" in str(rep["dropped_values"])


def test_two_grounded_rates_that_differ_are_asked_not_picked():
    text = "rate 59,250 per tonne, revised rate 58,900 per tonne"
    front = QuoteLine("a", "S", "TMT", rate=59250.0, rate_unit="tonne")
    rules = QuoteLine("b", "S", "TMT", rate=58900.0, rate_unit="tonne")
    line, rep = _read(front, rules, text)
    assert line.rate is None and "rate" in line.spans["_unverified"] and rep["disputed"]


def _fill(monkeypatch, text, row_updates):
    from molbhav.intake import cascade

    def fake(rows, m, cat):
        return [{**r, **row_updates} for r in rows], [{"field": k, "value": v} for k, v in row_updates.items()]

    monkeypatch.setattr(cascade, "fill_missing", fake)
    gi = GroundedIntake(_Sie(QuoteLine("b", "S", "x")), _Frontier(QuoteLine("a", "S", "x")))
    gi.fill_missing = object()
    line = QuoteLine("a", "S", "TMT", rate=59250.0, rate_unit="tonne")
    m = InboundMessage("m1", "t", "S", "2026-12-14T10:00:00", "text", raw_text=text, text=text)
    gi._fill_missing([line], m)
    return line


def test_a_freight_included_refill_is_kept_when_the_text_says_included_even_with_gst_alag(monkeypatch):
    line = _fill(monkeypatch, "दर ₹57,600 प्रति टन, GST वेगळा, भाडे समाविष्ट", {"freight": "included"})
    assert line.freight == "included" and "_disputed" not in line.spans


def test_a_freight_included_refill_the_text_contradicts_is_asked_not_stored(monkeypatch):
    for t in ("rate 59,250 per tonne, GST included, freight extra", "दर 57,600, भाडे वेगळे लागेल", "rate 59250, freight alag"):
        line = _fill(monkeypatch, t, {"freight": "included"})
        assert line.freight is None and "freight" in line.spans["_unverified"] and "freight" in line.spans["_disputed"]["fields"], t


def test_a_zero_loading_refill_the_text_contradicts_is_asked_not_stored(monkeypatch):
    line = _fill(monkeypatch, "rate 59250 per tonne, loading alag", {"loading_amount": 0})
    assert line.loading_amount is None and "loading_amount" in line.spans["_disputed"]["fields"]
    ok = _fill(monkeypatch, "rate 59250 per tonne, loading hamari taraf se", {"loading_amount": 0})
    assert ok.loading_amount == 0
