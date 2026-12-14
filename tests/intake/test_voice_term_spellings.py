from molbhav.contracts import InboundMessage
from molbhav.contracts import QuoteLine
from molbhav.intake.extract import _terms


def terms(t):
    m = InboundMessage("m1", "t1", "s1", "2026-12-02T10:00:00", "voice", raw_text=t, text=t)
    ql = QuoteLine("m1-q1", "s1", "x")
    _terms(ql, t, 0, len(t), m)
    return ql


def test_whisper_spelling_of_credit_cue():
    assert terms("दस दिन का उभार").credit_days == 10


def test_whisper_spelling_of_percent_word():
    assert terms("पचास पच्छत एडवांस").advance_pct == 50.0
