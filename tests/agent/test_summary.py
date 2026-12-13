"""FA20: the owner's five-line summary: numbers are facts, language follows the owner."""

import re

from molbhav.agent import summary as sm

FACTS = {"asked": ["Shree Ganesh Steel Traders", "Jagdamba Iron & Steel"], "answered": 2, "silent": [],
         "best": {"supplier": "Jagdamba Iron & Steel", "landed": 63496.98, "unit": "tonne", "first": 66000.0,
                  "save": 2503.02, "save_total": 5006.04, "pct": 3.8, "target": 64200.0, "vs_target": -703.02},
         "held": [{"supplier": "Patil Cement Agency", "rules": ["max_advance"]}], "approval": "Jagdamba Iron & Steel",
         "ordered": None, "open_questions": 0}


def test_five_lines_in_every_language_with_only_fact_numbers():
    for lang in sm.LANGS:
        lines = sm.render(FACTS, lang)
        assert len(lines) == 5
        assert sm.numbers_ok(lines, FACTS) == []
    en = sm.render(FACTS, "en")
    assert "63,496.98" in en[2] and "2,503.02" in en[2] and "703.02 under target" in en[2] and "3.8%" in en[2]
    assert "advance" in en[3] and "approve or reject" in en[4]


def test_a_stray_number_is_caught():
    lines = sm.render(FACTS, "en")
    lines[2] = lines[2].replace("63,496.98", "63,000.00")
    assert sm.numbers_ok(lines, FACTS) == [63000.0]


def test_no_offer_and_nothing_to_do():
    f = {**FACTS, "best": None, "held": [], "approval": None, "answered": 0, "silent": FACTS["asked"]}
    lines = sm.render(f, "hi")
    assert "ऑफ़र नहीं" in lines[2] and len(lines) == 5 and sm.numbers_ok(lines, f) == []


def test_whole_rupees_show_the_rupee_sign_and_no_paise_and_stay_facts():
    for lang in ("en", "hinglish", "hi", "mr"):
        lines = sm.render(FACTS, lang, whole=True)
        text = " ".join(lines)
        assert "Rs " not in text and "₹" in text
        assert not re.search(r"₹[0-9,]+\.[0-9]{2}", text)
        assert sm.numbers_ok(lines, FACTS) == []


def test_lower_bound_says_freight_at_actual():
    f = {**FACTS, "best": {**FACTS["best"], "lower_bound": True},
         "approval": None, "open_questions": 0, "ordered": {"supplier": "S04", "total": 132750.0, "lower_bound": True}}
    for lang in ("en", "hinglish", "hi", "mr"):
        lines = sm.render(f, lang)
        assert sum(sm.LB[lang] in ln for ln in lines) == 2, lines
    assert not any("freight at actual" in ln for ln in sm.render(FACTS, "en"))
