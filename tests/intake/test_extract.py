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
