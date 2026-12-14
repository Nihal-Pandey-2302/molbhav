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
