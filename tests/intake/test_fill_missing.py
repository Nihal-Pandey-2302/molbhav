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
