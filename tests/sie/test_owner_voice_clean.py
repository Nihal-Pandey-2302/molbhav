from molbhav.sie.owner_voice import clean_en


def test_whisper_slips_in_an_english_request_are_cleaned():
    assert clean_en("I need two tons of 12mm TM, T-bars by Friday") == "I need 2 tons of 12mm TMT-bars by Friday"
    assert clean_en("five bags of cement") == "5 bags of cement"


def test_only_a_number_word_before_a_unit_is_rewritten():
    assert clean_en("one of the suppliers said twelve hundred") == "one of the suppliers said twelve hundred"
    assert clean_en("मुझे दो टन चाहिए") == "मुझे दो टन चाहिए"
