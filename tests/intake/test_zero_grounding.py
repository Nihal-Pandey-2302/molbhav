from molbhav.intake.gemma_extract import ground_lines, zero_in_words


def test_stated_zero_is_grounded():
    t = "GST वेगळा, भाडे समाविष्ट, advance नाही, 7 दिवसांचे credit"
    lines, dropped = ground_lines([{"raw_item": "x", "advance_pct": 0, "credit_days": 7}], t)
    assert not dropped and lines[0]["advance_pct"] == 0


def test_zero_not_invented():
    t = "50% advance, rest on delivery. Freight Rs 2000"
    assert not zero_in_words("advance_pct", t)
    lines, dropped = ground_lines([{"raw_item": "x", "advance_pct": 0, "freight_amount": 0}], t)  # noqa: RUF059 CI lint: behaviour-neutral, 2026-12-19
    assert {d["field"] for d in dropped} == {"advance_pct", "freight_amount"}


def test_no_credit_is_zero_days():
    assert zero_in_words("credit_days", "Advance नाही आणि credit days नाहीत")
    assert zero_in_words("credit_days", "100% advance, no credit")
    assert not zero_in_words("credit_days", "credit 15 days, no advance")


def test_a_date_without_a_year_gets_the_messages_year():
    from molbhav.intake.gemma_extract import ground_lines

    ln = lambda d: [{"raw_item": "x", "delivery_date": d, "valid_until": None}]
    # "24 Dec se pehle delivery": the model guessed 2024; the message is from 2026-12-14
    lines, _ = ground_lines(ln("2024-12-24"), "24 Dec se pehle delivery", "2026-12-14T10:00:00+05:30")
    assert lines[0]["delivery_date"] == "2026-12-24"
    # early January, message late December: next year
    lines, _ = ground_lines(ln("2024-01-05"), "5 Jan tak", "2026-12-28T10:00:00+05:30")
    assert lines[0]["delivery_date"] == "2027-01-05"
    # the year is written: kept
    lines, _ = ground_lines(ln("2027-01-05"), "5 Jan 2027 tak", "2026-12-28T10:00:00+05:30")
    assert lines[0]["delivery_date"] == "2027-01-05"


def test_zero_supported_needs_the_fields_own_word():
    from molbhav.intake.gemma_extract import zero_supported

    assert zero_supported("credit_days", "Payment 25% advance, baaki credit days 0 (delivery par).")
    assert not zero_supported("advance_pct", "Payment 25% advance, baaki credit days 0 (delivery par).")  # that 0 is the credit's
    assert zero_supported("advance_pct", "advance लागत नाही आणि credit days नाहीत")
    assert zero_supported("credit_days", "advance लागत नाही आणि credit days नाहीत")
    assert zero_supported("advance_pct", "0% advance, 15 din credit")
    assert not zero_supported("credit_days", "0% advance, 15 din credit")
    assert not zero_supported("advance_pct", "TMT 12 mm Fe500D rate 59,250 per tonne, 25% advance.")
    assert not zero_supported("credit_days", "credit days 30, advance 10")


def test_zero_first_form_next_to_another_fields_word():
    from molbhav.intake.gemma_extract import zero_supported

    assert zero_supported("credit_days", "0% advance, credit 0 days")
    assert zero_supported("advance_pct", "0% advance, credit 0 days")
    assert zero_supported("credit_days", "advance 0%, credit 0 days")
    assert not zero_supported("advance_pct", "25% advance, credit 0 days")
    assert not zero_supported("credit_days", "0% advance, credit 15 days")
