from molbhav.intake.digits import digit_stream, grounds


def test_confusables_read_as_digits_and_are_flagged():
    (t,) = digit_stream("Rate SS,400 per ton")
    assert t.value == 55400 and t.fuzzy and t.text == "SS,400"
    assert grounds(55400, "Rate SS,400 per ton") == (True, True)
    assert grounds(55400, "Rate 55,400 per ton") == (True, False)


def test_all_letter_run_needs_money_or_unit_context():
    assert grounds(500, "SOO per bag") == (True, True)
    assert grounds(500, "Rs SOO") == (True, True)
    assert grounds(500, "Grade Fe SOO D") == (False, False)  # no price context: a grade, not a rate


def test_words_and_attached_letters_are_left_alone():
    for text in ["Rs.58/- per kg", "Fe500D", "Sales Order", "BOSS", "OSLO bag", "Saria 12 wala"]:
        assert all(not t.fuzzy for t in digit_stream(text)), text
    assert grounds(58, "Rs.58/- per kg") == (True, False)


def test_devanagari_digits_and_commas():
    assert grounds(55400, "रेट ५५,४०० रुपये") == (True, False)
    assert grounds(1450, "१४५०/- टन") == (True, False)


def test_two_character_runs_are_junk():
    assert all(not t.fuzzy for t in digit_stream("Z6 and Z4 and S5"))
    assert grounds(26, "Z6") == (False, False)
