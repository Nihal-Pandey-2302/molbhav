"""FA62: a rate read from an OCR confusable ("SS,400" for 55,400) still carries its span, next to `_confusable`."""
from molbhav.contracts import InboundMessage, QuoteLine
from molbhav.negotiate.grounded_intake import record_spans


def test_a_confusable_rate_keeps_its_span():
    text = "Jagdamba steel\nTMT 12mm\nSS,400 / ton"
    m = InboundMessage("m1", "t1", "S01", "t", "photo", raw_text=text, text=text)
    ln = QuoteLine("q1", "S01", "tmt", rate=55400.0, rate_unit="tonne")
    ln.spans["_confusable"] = {"fields": ["rate"]}
    record_spans([ln], m, text)
    sp = ln.spans["rate"]
    assert text[sp["start"]:sp["end"]] == "SS,400" and sp["text"] == "SS,400" and sp["msg_id"] == "m1"
    assert ln.spans["_confusable"] == {"fields": ["rate"]}


def test_an_exact_digit_match_still_wins_over_a_fuzzy_one():
    text = "SOO bags, rate 500"
    m = InboundMessage("m1", "t1", "S01", "t", "photo", raw_text=text, text=text)
    ln = QuoteLine("q1", "S01", "tmt", rate=500.0, rate_unit="bag")
    record_spans([ln], m, text)
    assert ln.spans["rate"]["text"] == "500"
