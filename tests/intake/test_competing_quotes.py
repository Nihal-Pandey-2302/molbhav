import json

from molbhav.contracts import InboundMessage, Item, from_json
from molbhav.intake import competing
from molbhav.intake.quotes import extract_quotes

REVISION = """Shree Ganesh Steel Traders
Quotation Q-101
TMT bar 12 mm Fe500D, 2 tonne
Rate Rs 58,000 per tonne + GST 18%

REVISED QUOTATION Q-101/R1 (replaces Q-101)
TMT bar 12 mm Fe500D, 2 tonne
Rate Rs 57,000 per tonne + GST 18%"""


def _cat():
    return [from_json(Item, json.dumps(x)) for x in json.load(open("world/catalogue.json"))]


def _msg(text):
    return InboundMessage("m", "t", "S01", "2026-12-14T10:00:00+05:30", "text", text=text, raw_text=text, lang="en")


def test_two_quotes_for_one_item_are_both_kept_and_marked():
    qs = extract_quotes(_msg(REVISION), _cat())
    assert sorted(q.rate for q in qs) == [57000.0, 58000.0]
    marks = [q.spans["_competing"] for q in qs]
    assert {m["of"] for m in marks} == {2}
    assert any("REVISED" in m["label"].upper() for m in marks)


def test_the_question_names_both_rates_from_the_lines():
    qs = extract_quotes(_msg(REVISION), _cat())
    q = competing.question(qs)
    assert "58,000" in q and "57,000" in q and q.endswith("Which one is your rate now?")


def test_a_single_quote_or_two_different_items_is_not_competing():
    one = extract_quotes(_msg("TMT bar 12 mm Fe500D, 2 tonne, Rate Rs 58,000 per tonne + GST 18%"), _cat())
    assert all("_competing" not in q.spans for q in one)
    assert competing.question(one) is None


def test_finish_restores_the_quote_the_model_dropped():
    rules = extract_quotes(_msg(REVISION), _cat())
    out = [{"raw_item": "TMT bar 12 mm Fe500D", "rate": 57000, "rate_unit": "tonne", "qty_unit": "tonne", "spans": {}}]  # model kept only the later
    fixed = competing.finish(out, rules, REVISION)
    assert sorted(float(x["rate"]) for x in fixed) == [57000.0, 58000.0]
    assert all(x["spans"].get("_competing") for x in fixed)


def test_finish_leaves_a_clean_answer_alone():
    out = [{"raw_item": "TMT bar 12 mm Fe500D", "rate": 58000, "rate_unit": "tonne", "qty_unit": "tonne", "spans": {}}]
    assert competing.finish(list(out), [], "x") == out


TWO_PAGE_TEXT = """# QUOTATION
Shree Ganesh Steel Traders, Pune
TMT bar 10 mm Fe500D, 1 tonne
Rate Rs 59,000 per tonne + GST 18%

# QUOTATION
Om Sai Metals, Pimpri
TMT bar 16 mm Fe500D, 1 tonne
Rate Rs 61,500 per tonne + GST 18%"""


def test_one_line_for_a_two_quote_text_is_never_left_unmarked():
    # the u07 class: an extractor returned only the first quote; the second price is in the text
    first = [{"raw_item": "TMT bar 10 mm Fe500D", "qty": 1, "rate": 59000, "rate_unit": "tonne", "qty_unit": "tonne", "gst_rate": 0.18, "spans": {}}]
    out = competing.finish(first, None, TWO_PAGE_TEXT)
    c = out[0]["spans"]["_competing"]
    assert c["unplaced"] == [61500.0]
    q = competing.question(out)
    assert "61,500" in q and "59,000" in q


def test_a_single_quote_text_is_not_flagged():
    t = "TMT bar 12 mm Fe500D, 2 tonne, Rate Rs 58,000 per tonne + GST 18%, freight Rs 1,500 extra, advance 50%, 7 days credit, Q-101"
    out = [{"raw_item": "TMT bar 12 mm Fe500D", "qty": 2, "rate": 58000, "rate_unit": "tonne", "qty_unit": "tonne", "gst_rate": 0.18,
            "freight_amount": 1500, "advance_pct": 50, "credit_days": 7, "spans": {}}]
    assert competing.finish(out, None, t)[0]["spans"] == {}


def test_the_second_price_is_found_in_any_common_spelling():
    import pytest

    base = {"raw_item": "TMT bar 10 mm Fe500D", "qty": 2, "rate": 58500, "rate_unit": "tonne", "qty_unit": "tonne"}
    for sp in ["Rs61,200 per tonne", "Rs.61,200/-", "61200 PMT", "₹ 61,200 /MT", "INR 61,200", "61,200 p.m.t.", "रु 61,200 प्रति टन", "61,200 per ton", "दर 61200/qtl"]:
        t = f"Shree Ganesh: TMT bar 10 mm Fe500D 2 tonne Rs 58,500 per tonne.\n\nOm Sai: TMT bar 16 mm Fe500D 2 tonne {sp} GST extra."
        out = competing.finish([dict(base, spans={})], None, t)
        assert out[0]["spans"].get("_competing", {}).get("unplaced") == [61200.0], sp
    pytest.importorskip("molbhav")


def test_ids_dates_and_spec_numbers_are_not_prices():
    base = {"raw_item": "TMT bar 12 mm Fe500D", "qty": 2, "rate": 58000, "rate_unit": "tonne", "qty_unit": "tonne"}
    t = "Quotation Q-101/R1 dated 02/12/2026 GSTIN 27AAAAA0000A1Z5 Phone +91 98 2255 0147\nTMT bar 12 mm Fe500D 2 tonne Rs 58,000 per tonne, freight Rs 1,200 per tonne extra"
    assert competing.finish([dict(base, spans={})], None, t)[0]["spans"] == {}
