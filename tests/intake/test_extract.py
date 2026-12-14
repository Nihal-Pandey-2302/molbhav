from molbhav.contracts import InboundMessage
from molbhav.intake.extract import extract, resolve_date, unit_of


class Fake:
    def __init__(self, ents):
        self.ents = ents

    def extract(self, model, text, labels=None, **kw):
        return {"entities": self.ents}


def ent(text, label, full):
    i = full.index(text)
    return {"text": text, "label": label, "start": i, "end": i + len(text), "score": 0.9}


def msg(t):
    return InboundMessage("m1", "t1", "s1", "2026-12-02T10:00:00", "text", raw_text=t, text=t)


def test_hinglish_line_with_terms():
    t = "12 mm saria 58 rs kilo, GST alag, delivery free, 15 din credit"
    ents = [ent("12 mm saria", "item", t), ent("58 rs kilo", "rate", t), ent("GST alag", "gst", t)]
    (q,) = extract(msg(t), Fake(ents))
    assert q.raw_item == "12 mm saria" and q.rate == 58 and q.rate_unit == "kg"
    assert q.gst_included is False and q.freight == "included" and q.credit_days == 15
    assert t[q.spans["rate"]["start"] : q.spans["rate"]["end"]] == "58"


def test_marathi_words():
    t = "बारा एमएम सळई भाव अठ्ठावन रुपये किलो, जीएसटी वेगळा, पेमेंट १५ दिवसात"
    ents = [ent("बारा एमएम सळई", "item", t), ent("अठ्ठावन रुपये किलो", "rate", t)]
    (q,) = extract(msg(t), Fake(ents))
    assert q.rate == 58 and q.gst_included is False and q.credit_days == 15


def test_gst_unstated_is_none():
    t = "TMT 12 mm 58500 per tonne"
    (q,) = extract(msg(t), Fake([ent("TMT 12 mm", "item", t), ent("58500 per tonne", "rate", t)]))
    assert q.gst_included is None and q.rate_unit == "tonne" and q.rate == 58500


def test_two_items_split():
    t = "12 mm 58 kilo; cement 360 bag"
    ents = [
        ent("12 mm", "item", t),
        ent("58", "rate", t),
        ent("cement", "item", t),
        {"text": "360 bag", "label": "rate", "start": t.index("360"), "end": len(t), "score": 0.9},
    ]
    a, b = extract(msg(t), Fake(ents))
    assert a.rate == 58 and b.rate == 360 and b.rate_unit == "bag"


def test_no_item_no_lines():
    assert extract(msg("ok"), Fake([])) == []


def test_dates_and_units():
    assert resolve_date("kal", "2026-12-02T10:00:00") == "2026-12-03"
    assert resolve_date("Friday", "2026-12-02T10:00:00") == "2026-12-04"
    assert resolve_date("12/12", "2026-12-02T10:00:00") == "2026-12-12"
    assert unit_of("per quintal") == "quintal" and unit_of("५८ रुपये किलो") == "kg"


def test_pdf_table_with_terms():
    from molbhav.intake.rules import extract_rules

    t = (
        "Quotation\n\n"
        "|   Sr | Description | HSN | Qty | Unit | Rate (Rs) | GST% |\n"
        "|------|-------------|-----|-----|------|-----------|------|\n"
        "|    1 | TMT Bar Fe500D 12 mm | 7214 | 10 | MT | 55,200 | 18 |\n"
        "|    2 | TMT Bar Fe500D 16 mm | 7214 | 10 | MT | 54,700 | 18 |\n\n"
        "Terms\n\n1. Rates are exclusive of GST, to be charged extra as applicable. "
        "2. Freight included, delivery at your Pune site. 3. Payment: 7 days credit from date of "
        "invoice. 4. Quotation valid for 5 days from the date above, i.e. up to 07-Dec-2026."
    )
    m = msg(t)
    a, b = extract_rules(m, [])
    assert (a.rate, a.rate_unit, a.qty, a.qty_unit, a.gst_rate) == (
        55200,
        "tonne",
        10,
        "tonne",
        0.18,
    )
    assert b.rate == 54700 and b.grade == "FE500D"
    assert a.gst_included is False and a.freight == "included" and a.credit_days == 7
    assert a.valid_until == "2026-12-07"
    assert t[a.spans["rate"]["start"] : a.spans["rate"]["end"]] == "55,200"


def test_spoken_terms_in_hindi_marathi_and_english():
    from molbhav.intake.rules import extract_rules, spoken_grade

    assert spoken_grade("सळई फे पाँच सौ डी का भाव") == "Fe500D"
    assert spoken_grade("rate for sixteen MM F E five hundred D rebar") == "Fe500D"
    assert spoken_grade("अल्ट्राटेक तिरपन ग्रेड का रेट") == "OPC53"
    t = "बारह एमएम सरिया का भाव पचपन हज़ार रुपये टन है. जीएसटी अलग से. पंद्रह दिन का उधार. पचास प्रतिशत एडवांस."
    (q,) = extract_rules(msg(t), [])
    assert q.credit_days == 15 and q.advance_pct == 50 and q.gst_included is False


def test_voice_rules_mark_fuzzy_numbers():
    from molbhav.contracts import InboundMessage
    from molbhav.intake.rules import extract_rules

    t = "अल्ट्राटेक पीपीसी सिमेंट सरेट चाशे वीस रुपई बैग आहे"
    m = InboundMessage("v1", "t", "s", "2026-12-02T10:00:00", "voice", raw_text=t, text=t)
    (q,) = extract_rules(m, [])
    assert q.rate == 420 and q.spans["_fuzzy"]["fields"] == ["rate"]
    m2 = InboundMessage("v1", "t", "s", "2026-12-02T10:00:00", "text", raw_text=t, text=t)
    (q2,) = extract_rules(m2, [])
    assert q2.rate != 420 and "_fuzzy" not in q2.spans  # typed text is not read tolerantly


def test_brand_must_be_a_catalogue_brand_not_a_letterhead():
    from molbhav.contracts import InboundMessage, QuoteLine
    from molbhav.intake import extract as ex

    text = "Raj Infra Supplies: ACC PPC cement 50 kg bag Rs 440 per bag"
    msg = InboundMessage("m", "t", "S01", "2026-12-14T10:00:00+05:30", "text", text=text)
    ql = QuoteLine("m-q1", "S01", "ACC PPC cement")
    ex._apply(ql, {"label": "brand", "text": "Raj Infra Supplies", "start": 0, "end": 18}, text, msg)
    assert ql.brand is None
    ex._apply(ql, {"label": "brand", "text": "acc", "start": 19, "end": 22}, text, msg)
    assert ql.brand == "ACC"
