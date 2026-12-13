from molbhav.intake.silent_terms import apply


def L(**k):
    return [{"raw_item": "TMT 12mm", "rate": 58, "rate_unit": "tonne", "freight": "included", "freight_amount": 500, "gst_rate": 0.18, "gst_included": False, **k}]


def test_silent_freight_and_gst_stay_not_stated():
    lines, cleared = apply(L(), "TMT 12mm rate 58 per kg, qty 2 tonne")
    assert lines[0]["freight"] is None and lines[0]["freight_amount"] is None
    assert lines[0]["gst_rate"] is None and lines[0]["gst_included"] is None
    assert lines[0]["rate_unit"] == "kg" and {c["field"] for c in cleared} >= {"freight", "gst_rate", "rate_unit"}


def test_stated_terms_are_kept_in_english_hindi_and_marathi():
    for t in ("TMT 58000 per tonne, GST extra, freight free", "सरिया 58000 प्रति टन, जीएसटी अलग, भाडा फ्री", "सळई 58000 प्रति टन, जीएसटी वेगळा, वाहतूक मोफत"):
        lines, _ = apply(L(), t)
        assert lines[0]["freight"] == "included" and lines[0]["gst_rate"] == 0.18 and lines[0]["rate_unit"] == "tonne", t


def test_a_rate_written_in_both_units_is_left_alone():
    lines, _ = apply(L(), "58000 per tonne, i.e. 58 per kg; GST 18%; delivery included")
    assert lines[0]["rate_unit"] == "tonne"
