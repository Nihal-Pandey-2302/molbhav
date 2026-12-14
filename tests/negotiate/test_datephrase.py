from datetime import date

import pytest

from molbhav.negotiate.datephrase import resolve

REF = date(2026, 12, 14)


@pytest.mark.parametrize("text,want", [
    ("agle mahine ki 10 tak delivery ho jayegi", "2027-01-10"),
    ("next month 10th", "2027-01-10"),
    ("अगले महीने की 5 तारीख", "2027-01-05"),
    ("पुढच्या महिन्यात १० तारखेला", "2027-01-10"),
    ("do hafte baad", "2026-12-28"),
    ("delivery in 2 weeks", "2026-12-28"),
    ("दो हफ्ते बाद", "2026-12-28"),
    ("2 आठवड्यांनंतर", "2026-12-28"),
    ("पुढच्या आठवड्यात", "2026-12-21"),
    ("agle hafte tak", "2026-12-21"),
    ("5 din mein delivery", "2026-12-19"),
    ("3 दिवसांनी", "2026-12-17"),
    ("parso", "2026-12-16"),
])
def test_relative_phrases_resolve_from_the_message_date(text, want):
    assert resolve(text, REF) == want


@pytest.mark.parametrize("text", ["rate 59000 per tonne", "payment 15 din mein", "15 din credit mein",
                                  "do hafte baad payment", "12 mm TMT 2 tonne"])
def test_payment_terms_and_plain_quotes_are_not_dates(text):
    assert resolve(text, REF) is None


def test_a_year_end_month_rolls_into_the_next_year():
    assert resolve("next month 3rd", date(2026, 12, 30)) == "2027-01-03"
