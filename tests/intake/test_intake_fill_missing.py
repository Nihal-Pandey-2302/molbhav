import json
from pathlib import Path

import pytest

from molbhav.contracts import InboundMessage, Item, from_json
from molbhav.intake.cascade import fill_missing

CAT = [from_json(Item, json.dumps(x)) for x in json.loads(Path("world/catalogue.json").read_text())]


def msg(text, lang="hi"):
    return InboundMessage("m", "t", "S", "2026-12-14", "text", raw_text=text, text=text, lang=lang)


@pytest.mark.parametrize("text,unit,freight", [
    ("सरिया 10 mm का रेट 61 रुपई किलो है, GST अलग, भाड़ा शामिल", "kg", "included"),
    ("TMT 12mm Fe500D\n57,200 / tonne\nGST extra\nfreight included", "tonne", "included"),
    ("₹57,000 प्रति टन, GST वेगळा, भाडे समाविष्ट", "tonne", "included"),
])  # fmt: skip
def test_rules_restore_what_the_reader_dropped(text, unit, freight):
    rate = {"kg": 61, "tonne": 57200}[unit] if "57,000" not in text else 57000
    lines, filled = fill_missing([{"raw_item": "x", "rate": rate, "rate_unit": None, "freight": None, "gst_included": False}], msg(text), CAT)
    assert lines[0]["rate_unit"] == unit and lines[0]["freight"] == freight
    assert lines[0]["gst_included"] is False  # an existing value is never changed
    assert {f["field"] for f in filled} >= {"rate_unit", "freight"}


def test_no_fill_when_the_rate_is_not_in_the_text():
    lines, filled = fill_missing([{"rate": 99999, "rate_unit": None}], msg("रेट 58 रुपये किलो"), CAT)
    assert lines[0]["rate_unit"] is None and filled == []


def test_gst_extra_is_not_flipped_by_freight_included():
    from molbhav.intake.quotes import extract_quotes

    q = extract_quotes(msg("12mm TMT 55,000 per tonne, GST extra, freight included", "en"), CAT)[0]
    assert q.gst_included is False and q.freight == "included"


def test_photo_with_confusable_devanagari_digits_escalates():
    from molbhav.intake.cascade import trust_reasons

    m = InboundMessage("m", "t", "S", "2026-12-14", "photo", raw_path="x.jpg", lang="mr")
    text = "१२ एमएम सळई ६६,८०० रुपये टन, जीएसटी वेगळा"
    lines = [{"raw_item": "x", "rate": 66800, "rate_unit": "tonne", "gst_included": False}]
    assert "confusable_digits" in trust_reasons(m, text, lines, [], {66800.0})
    lines[0]["rate"] = 57200
    assert "confusable_digits" in trust_reasons(m, "रेट ५७,२०० टन", [{**lines[0], "rate": 57200}], [], {57200.0})  # a 5 in the number is enough to doubt it
    m.kind = "text"
    assert "confusable_digits" not in trust_reasons(m, text, [{"rate": 66800, "rate_unit": "tonne", "gst_included": False}], [], {66800.0})


def test_pdf_page_ocr_setting(monkeypatch):
    import importlib

    r = importlib.import_module("molbhav.intake.read")

    monkeypatch.delenv("MOLBHAV_SIE_MODE", raising=False)
    monkeypatch.delenv("MOLBHAV_PDF_OCR", raising=False)
    assert not r._pdf_page_ocr()  # measured path unchanged
    monkeypatch.setenv("MOLBHAV_SIE_MODE", "live")
    assert r._pdf_page_ocr()
    monkeypatch.setenv("MOLBHAV_PDF_OCR", "off")
    assert not r._pdf_page_ocr()


@pytest.mark.parametrize("text,lang", [
    ("वगदुंबा स्टील १२ एमएम स्लबई Fe500D रेट ६६७०० /- टन GST अलग डिलिहरी फ्री (पुणे)", "hi"),
    ("सर्या 12 mm का रेट 58 रुपई किलो है, GST अलग, डिलिवरी प्री, पेमेंट 15 दिन में.", "hi"),
    ("१२ एमएम सळई ५५,००० रुपये प्रति टन + १८% जीएसटी वेगळा, डिलीव्हरी मोफत", "mr"),
])  # fmt: skip
def test_delivery_free_spellings_and_asr_errors_read_as_freight_included(text, lang):
    from molbhav.intake.quotes import extract_quotes

    q = extract_quotes(msg(text, lang), CAT)[0]
    assert q.freight == "included" and q.gst_included is False and q.rate_unit in ("tonne", "kg")


def test_devanagari_rate_with_slash_dash_is_66700_per_tonne():
    from molbhav.intake.quotes import extract_quotes

    q = extract_quotes(msg("रेट ६६७०० /- टन GST अलग", "hi"), CAT)[0]
    assert (q.rate, q.rate_unit) == (66700.0, "tonne")


def test_photo_slip_with_confusable_rate_still_fills_unit_gst_freight():
    import json

    from molbhav.contracts import InboundMessage, Item, from_json
    from molbhav.intake.cascade import fill_missing

    c = json.load(open("world/catalogue.json"))  # noqa: SIM115 CI lint: behaviour-neutral, 2026-12-19
    cat = [from_json(Item, json.dumps(i)) for i in (c["items"] if isinstance(c, dict) else c)]
    txt = "Shree Ganesh Steel\nTMT 12mm Fe500D\nSS,400 / ton\nGST 18% extra\nfreight extra\n(Hadapsar site)"
    m = InboundMessage("L15", "t", "S01", "2026-12-13T10:00:00", "photo", text=txt, lang="en")
    out, filled = fill_missing([{"raw_item": "TMT 12mm Fe500D", "rate": 55400, "rate_unit": None, "gst_included": None, "gst_rate": None, "freight": None}], m, cat)
    assert (out[0]["rate_unit"], out[0]["gst_included"], out[0]["gst_rate"], out[0]["freight"]) == ("tonne", False, 0.18, "extra_actual")
    assert {f["field"] for f in filled} >= {"rate_unit", "gst_included", "freight"}
