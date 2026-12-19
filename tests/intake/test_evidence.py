from molbhav.contracts import InboundMessage, QuoteLine
from molbhav.intake import evidence as ev

TEXT = "Rate 55,800 per MT freight included"


def _lines(start, end):
    ql = QuoteLine("q", "S1", "x")
    ql.spans["rate"] = {"msg_id": "m", "start": start, "end": end, "text": TEXT[start:end]}
    return [ql]


def test_voice_word_times():
    words = [{"w": w, "s": i * 0.5, "e": i * 0.5 + 0.4} for i, w in enumerate(TEXT.split())]
    lay = {"kind": "voice", "words": words}
    e = ev.locate(TEXT, lay, "voice", 5, 11)
    assert (e["start_s"], e["end_s"], e["words"]) == (0.5, 0.9, ["55,800"])


def test_photo_block_matched_by_digits_despite_ocr_noise():
    lay = {"kind": "photo", "blocks": [
        {"text": "Bharat Steel", "page": 1, "box": [0.1, 0.1, 0.5, 0.15]},
        {"text": "TMT FeS00D Rs 55,800 per MT", "page": 1, "box": [0.1, 0.3, 0.9, 0.4]}]}
    e = ev.locate(TEXT, lay, "photo", 5, 11)
    assert e["box"] == [0.1, 0.3, 0.9, 0.4] and e["granularity"] == "block"


def test_photo_without_a_matching_block_is_a_marked_estimate():
    lay = {"kind": "photo", "blocks": [{"text": "xx", "page": 1, "box": [0.1, 0.2, 0.9, 0.8]}]}
    e = ev.locate("a\nRate 55,800", lay, "photo", 7, 13)
    assert e["approximate"] and e["granularity"] == "line-estimate" and e["line"] == 2


def test_attach_text_and_no_layout(tmp_path):
    msg = InboundMessage("m", "t", "S1", "x", "text", raw_text=TEXT)
    lines = _lines(5, 11)
    ev.attach(lines, msg)
    assert lines[0].spans["rate"]["evidence"] == {"carrier": "text", "start": 5, "end": 11}


def test_photo_with_letters_for_digits_reads_the_rate_and_flags_it():
    import json

    from molbhav.contracts import InboundMessage, Item, from_json
    from molbhav.intake.quotes import extract_quotes

    c = json.load(open("world/catalogue.json"))  # noqa: SIM115 CI lint: behaviour-neutral, 2026-12-19
    cat = [from_json(Item, json.dumps(i)) for i in (c["items"] if isinstance(c, dict) else c)]
    txt = "Shree Ganesh Steel\nTMT 12mm Fe500D\nSS,400 / ton\nGST 18% extra\nfreight extra\n(Hadapsar site)"
    m = InboundMessage("L15", "t", "S01", "2026-12-13T10:00:00", "photo", text=txt, lang="en")
    (q,) = extract_quotes(m, cat)
    assert (q.rate, q.rate_unit, q.gst_included, q.gst_rate, q.freight) == (55400.0, "tonne", False, 0.18, "extra_actual")
    assert q.spans["_fuzzy"]["fields"] == ["rate"]


def test_slip_header_merges_and_pack_size_is_not_qty():
    import json

    from molbhav.contracts import InboundMessage, Item, from_json
    from molbhav.intake.quotes import extract_quotes

    c = json.load(open("world/catalogue.json"))  # noqa: SIM115 CI lint: behaviour-neutral, 2026-12-19
    cat = [from_json(Item, json.dumps(i)) for i in (c["items"] if isinstance(c, dict) else c)]
    txt = "Patil Cement Agency\nUltraTech PPC cement 50 kg bag\nUltraTech PPC 50 kg दर: ₹५५१ / बॅग (GST सहित) 200 बॅग — हडपसर"
    m = InboundMessage("x", "t", "S03", "2026-12-14T10:00:00", "photo", text=txt, lang="mr")
    (q,) = extract_quotes(m, cat)
    assert (q.rate, q.rate_unit, q.qty, q.gst_included) == (551.0, "bag", 200.0, True)
    m2 = InboundMessage("y", "t", "S13", "2026-12-14T10:00:00", "photo", text="Rate: Rs 224/pc (GST extra) Freight: Included (Hadapsar)", lang="en")
    (q2,) = extract_quotes(m2, cat)
    assert (q2.rate, q2.gst_included, q2.freight) == (224.0, False, "included")


def test_scanned_pdf_with_one_cell_per_line_is_read_as_a_table():
    import json

    from molbhav.contracts import InboundMessage, Item, from_json
    from molbhav.intake.quotes import extract_quotes

    c = json.load(open("world/catalogue.json"))  # noqa: SIM115 CI lint: behaviour-neutral, 2026-12-19
    cat = [from_json(Item, json.dumps(i)) for i in (c["items"] if isinstance(c, dict) else c)]
    cells = ["क्र.", "विवरण", "HSN", "मात्रा", "एकक", "दर (रु.)", "GST", "1", "बीस एमएम सरिया", "7214", "5", "tonne", "53,450", "18 extra"]
    txt = "# Sharma\n---\n" + "\n".join(cells) + "\n## शर्तें\n1. जीएसटी 18% अलग।"
    (q,) = extract_quotes(InboundMessage("m", "t", "S1", "2026-12-02T10:00:00", "pdf", text=txt, lang=None), cat)
    assert (q.rate, q.rate_unit, q.qty, q.gst_included) == (53450.0, "tonne", 5.0, False)
    assert txt[q.spans["rate"]["start"] : q.spans["rate"]["end"]] == "53,450"
