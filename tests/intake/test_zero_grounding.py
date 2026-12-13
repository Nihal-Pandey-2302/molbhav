from molbhav.intake.gemma_extract import ground_lines, zero_in_words


def test_stated_zero_is_grounded():
    t = "GST वेगळा, भाडे समाविष्ट, advance नाही, 7 दिवसांचे credit"
    lines, dropped = ground_lines([{"raw_item": "x", "advance_pct": 0, "credit_days": 7}], t)
    assert not dropped and lines[0]["advance_pct"] == 0


def test_zero_not_invented():
    t = "50% advance, rest on delivery. Freight Rs 2000"
    assert not zero_in_words("advance_pct", t)
    lines, dropped = ground_lines([{"raw_item": "x", "advance_pct": 0, "freight_amount": 0}], t)
    assert {d["field"] for d in dropped} == {"advance_pct", "freight_amount"}


def test_no_credit_is_zero_days():
    assert zero_in_words("credit_days", "Advance नाही आणि credit days नाहीत")
    assert zero_in_words("credit_days", "100% advance, no credit")
    assert not zero_in_words("credit_days", "credit 15 days, no advance")
