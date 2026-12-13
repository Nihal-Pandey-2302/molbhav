"""FA26b: a reply that states a rate without naming the item is read again with the enquired item in front."""

from molbhav.contracts import InboundMessage, QuoteLine
from molbhav.negotiate.grounded_intake import GroundedIntake


class _Sie:
    def extract(self, m):
        return []


class _Frontier:
    tokens_in = tokens_out = 0

    def __init__(self):
        self.intents: dict = {}
        self.seen = []

    def extract_text(self, m, text, images=None):
        self.seen.append(text)
        if text.startswith("12 mm TMT"):  # only with the item in front does the reader produce a line
            return [QuoteLine("q1", m.supplier_id, "", rate=56700.0, rate_unit="tonne")]
        return []


def _msg(text):
    return InboundMessage("m1", "t1", "S01", "t", "text", raw_text=text, text=text)


def test_a_rate_reply_with_no_item_gets_a_second_read_with_the_item_in_front():
    f = _Frontier()
    gi = GroundedIntake(_Sie(), f)
    gi.context_item = "12 mm TMT"
    lines = gi.extract(_msg("Sir, aaj ka rate 56,700 per tonne hai"))
    assert len(lines) == 1 and lines[0].rate == 56700.0 and lines[0].raw_item == "12 mm TMT"
    assert gi.report["m1"]["context_item"] == "12 mm TMT" and len(f.seen) == 2


def test_no_second_read_without_a_number_or_a_context_item():
    f = _Frontier()
    gi = GroundedIntake(_Sie(), f)
    gi.context_item = "12 mm TMT"
    assert gi.extract(_msg("ok sir will check and tell you")) == [] and len(f.seen) == 1
    f2 = _Frontier()
    gi2 = GroundedIntake(_Sie(), f2)
    assert gi2.extract(_msg("rate 56,700 per tonne")) == [] and len(f2.seen) == 1


def test_spans_record_where_each_number_sits():
    from molbhav.contracts import InboundMessage, QuoteLine
    from molbhav.negotiate.grounded_intake import record_spans

    text = "rate 56,700 per tonne, credit 15 din"
    m = InboundMessage("m1", "t1", "S01", "t", "text", raw_text=text, text=text)
    ln = QuoteLine("q1", "S01", "tmt", rate=56700.0, rate_unit="tonne", credit_days=15)
    record_spans([ln], m, text)
    sp = ln.spans["rate"]
    assert text[sp["start"]:sp["end"]] == "56,700" and sp["msg_id"] == "m1" and "evidence" in sp
    assert text[ln.spans["credit_days"]["start"]:ln.spans["credit_days"]["end"]] == "15"
