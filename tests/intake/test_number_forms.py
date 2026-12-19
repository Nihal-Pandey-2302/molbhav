"""Prices written in words or Indian formats: each becomes the right Decimal, or is marked unclear (fuzzy) so the agent asks.
Sunday's judges type or say prices any way they like; a silent wrong number (bare "hazaar" read as 1000) is the failure this guards."""

from decimal import Decimal

import pytest

from molbhav.intake.numbers import parse_numbers


def one(text):
    ns = parse_numbers(text)
    assert len(ns) == 1, (text, [(n.value, n.text) for n in ns])
    return ns[0]


@pytest.mark.parametrize(
    "text",
    [
        "chhappan hazaar paanch sau", "chhappan hazar panch sau", "56.5k", "56,500/-", "₹56500/-", "Rs 56,500", "0.565 lakh", "56500.00",
        "५६,५००", "५६५००", "56५00", "५६ हजार ५०० रुपये", "छप्पन हजार पाँच सौ", "छप्पन्न हजार पाचशे", "छपन्न हजार पाचशे",
        "छप्पन हजार पाचशे रुपये", "56 hazaar 500", "56.5 hazaar", "sade chhappan hazaar", "साढ़े छप्पन हज़ार", "साडे छपन्न हजार",
        "56 thousand 500", "fifty six thousand five hundred",
    ],
)
def test_56500_in_every_form(text):
    n = one(text)
    assert Decimal(str(n.value)) == Decimal(56500), (text, n.value)
    assert not n.fuzzy, text


@pytest.mark.parametrize(
    "text,expected",
    [("1,23,456", "123456"), ("1.5 lakh", "150000"), ("0.565 lakh", "56500"), ("2 crore", "20000000"), ("५८ रुपये", "58"), ("56k", "56000")],
)
def test_other_indian_formats(text, expected):
    assert Decimal(str(one(text).value)) == Decimal(expected)


def test_every_marathi_number_word_41_to_99_is_known():
    from molbhav.intake.numbers import WORDS

    # one spelling per number, the one a Marathi speaker's keyboard gives; a gap here made "छपन्न हजार" read as 1000
    mr = ["एक्केचाळीस", "बेचाळीस", "त्रेचाळीस", "चव्वेचाळीस", "पंचेचाळीस", "शेहेचाळीस", "सत्तेचाळीस", "अठ्ठेचाळीस", "एकोणपन्नास", "पन्नास", "एक्कावन्न", "बावन्न", "त्रेपन्न", "चोपन्न", "पंचावन्न", "छप्पन्न", "सत्तावन्न", "अठ्ठावन्न", "एकोणसाठ", "साठ", "एकसष्ठ", "बासष्ठ", "त्रेसष्ठ", "चौसष्ठ", "पासष्ठ", "सहासष्ठ", "सदुसष्ठ", "अडुसष्ठ", "एकोणसत्तर", "सत्तर", "एक्काहत्तर", "बाहत्तर", "त्र्याहत्तर", "पंच्याहत्तर", "शहात्तर", "सत्याहत्तर", "अठ्ठ्याहत्तर", "एकोणऐंशी", "ऐंशी", "एक्क्याऐंशी", "ब्याऐंशी", "त्र्याऐंशी", "पंच्याऐंशी", "शहाऐंशी", "सत्त्याऐंशी", "अठ्ठ्याऐंशी", "एकोणनव्वद", "नव्वद", "ब्याण्णव", "त्र्याण्णव", "पंच्याण्णव", "शहाण्णव", "सत्याण्णव", "अठ्ठ्याण्णव", "नव्व्याण्णव"]
    for w in mr:
        n = one(w + " हजार")
        assert n.value % 1000 == 0 and 41000 <= n.value <= 99000 and not n.fuzzy, (w, n.value)
        assert w in WORDS or w in ("पन्नास", "साठ", "सत्तर", "ऐंशी", "नव्वद"), w


@pytest.mark.parametrize("text", ["bavan hazaar", "chhiyasath hazaar", "xyzzy hazaar", "शिंचाळ हजार"])
def test_an_unknown_word_before_a_bare_multiplier_is_unclear_not_1000(text):
    ns = parse_numbers(text)
    assert ns and all(n.fuzzy for n in ns), (text, [(n.value, n.fuzzy) for n in ns])


@pytest.mark.parametrize("text,val", [("sirf hazaar rupaye", 1000), ("rate hazaar", 1000), ("ek hazaar", 1000), ("हजार रुपये", 1000)])
def test_a_plain_hazaar_with_filler_is_still_1000(text, val):
    n = parse_numbers(text)[0]
    assert n.value == val and not n.fuzzy


def test_a_rate_with_a_ceiling_phrase_keeps_the_number():
    n = one("4m 56,500 se upar nhi jayenge".replace("4m", ""))
    assert Decimal(str(n.value)) == Decimal(56500)
