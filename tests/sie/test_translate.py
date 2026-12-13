from molbhav.sie.translate import check, numbers


def test_numbers_are_compared_across_scripts_and_comma_forms():
    assert numbers("रेट ५८,००० रुपये, 12 mm") == ["12", "58000"]
    assert check("12 एमएम का रेट ५८,००० प्रति टन", "Rate of 12 mm is Rs. 58,000 per ton")[0]


def test_a_changed_added_or_dropped_number_fails():
    assert not check("रेट 58,000 प्रति टन", "rate 55,000 per ton")[0]
    assert not check("रेट 58,000 प्रति टन", "rate 58,000 per ton, 7 days credit")[0]
    assert not check("रेट 58,000, 7 दिन उधार", "rate 58,000")[0]


def test_gst_polarity_flip_is_caught_both_ways():
    assert not check("रेट 58,000, जीएसटी अलग", "rate 58,000, GST included")[0]
    assert not check("रेट 58,000, जीएसटी सहित", "rate 58,000, GST extra")[0]
    assert check("रेट 58,000, जीएसटी अलग", "rate 58,000, GST extra")[0]


def test_protected_names_survive_or_the_translation_is_rejected():
    from molbhav.sie.translate import check_protected, protect

    sent, names = protect("१२ एमएम सरिया का रेट 58,000", [("१२ एमएम सरिया", "TMT bar 12 mm Fe500D")], [("शिव स्टील", "Shiv Steel")])
    assert sent.startswith("TMT bar 12 mm Fe500D") and names == ["TMT bar 12 mm Fe500D"]
    assert check_protected("Rate of TMT bar 12 mm Fe500D is 58,000", names)[0]
    assert check_protected("Rate of TMT bar 12 mm Fe500 is 58,000", names)[0] is False
    assert not check_protected("Rate of 12 mm grit is 58,000", names)[0]


def test_terms_are_checked_against_what_the_reader_extracted():
    from molbhav.sie.translate import check_terms

    f = [{"gst_included": False, "freight": "extra_actual"}]
    assert check_terms("शुक्रवार तक", "by Friday, GST extra, freight at actuals", f)[0]
    assert not check_terms("x", "GST included, freight at actuals", f)[0]
    assert not check_terms("x", "GST extra, delivery free", f)[0]
    assert not check_terms("x", "GST extra, freight fixed", f)[0]
    assert not check_terms("शुक्रवार तक", "by Thursday", f)[0]
    assert check_terms("x", "price 5800", None)[0]
