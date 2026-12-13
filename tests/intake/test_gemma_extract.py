from molbhav.intake import gemma_extract as ge


def test_numbers_not_in_the_text_are_dropped():
    text = "TMT 12mm Fe500D 55,800 per tonne, GST extra 18%, freight 1,500 extra"
    lines = [{"raw_item": "TMT 12mm", "rate": 55800, "qty": 2, "freight_amount": 1500, "gst_rate": 0.18, "credit_days": 30}]
    out, dropped = ge.ground_lines(lines, text)
    assert out[0]["rate"] == 55800 and out[0]["freight_amount"] == 1500 and out[0]["gst_rate"] == 0.18
    assert out[0]["qty"] is None and out[0]["credit_days"] is None
    assert {d["field"] for d in dropped} == {"qty", "credit_days"}


def test_devanagari_digits_and_json_parse():
    assert ge.ground_lines([{"rate": 5800}], "रेट ५८०० प्रति टन")[0][0]["rate"] == 5800
    assert ge.parse_lines('Here: [{"rate": 1}, 3]') == [{"rate": 1}]
    assert ge.parse_lines("no json") == []
