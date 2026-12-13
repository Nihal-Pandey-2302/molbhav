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
