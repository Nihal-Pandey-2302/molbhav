from molbhav.sie.serverless_check import numbers_recalled, ocr_text, parse_guard, similarity


def test_parse_guard():
    assert parse_guard("Safety: Unsafe\nCategories: Violent, PII") == ("Unsafe", ["Violent", "PII"])
    assert parse_guard("Safety: Safe\nCategories: None")[0] == "Safe"
    assert parse_guard("gibberish")[0] == "Unknown"


def test_scores():
    assert similarity("Rate 58/- kilo", "rate 58/- KILO") == 1.0
    assert numbers_recalled("सरिया 12 रेट 58", "12 58 99") == (2, 2)
    assert numbers_recalled("12 58", "12") == (1, 2)
    assert ocr_text({"entities": [{"text": "a"}, {"text": "b"}]}) == "a\nb"
