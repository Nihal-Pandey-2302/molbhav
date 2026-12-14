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


def test_whisper_spellings_of_per_tonne_and_per_bag():
    from molbhav.intake.extract import unit_of

    for t in ("56,100 रुपए प्रतीतन", "2100 रुपे सतीकन", "155 रुपाईटन", "रुपये प्रती टेन"):
        assert unit_of(t) == "tonne", t
    assert unit_of("358 प्रती गए") == "bag"
    assert unit_of("तन मन") is None  # the price word is required


def test_whisper_spellings_of_freight_words():
    from molbhav.contracts import QuoteLine  # noqa: F401
    from molbhav.intake.extract import _EXTRA, _FREE

    assert _EXTRA.search("भाड़ा वेगल") and _FREE.search("साइट तक डिलीवरी फिर्ट")
