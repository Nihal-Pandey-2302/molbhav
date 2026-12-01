import json

from molbhav.agent.llm import Reply
from molbhav.contracts import InboundMessage, QuoteLine
from molbhav.negotiate.frontier_intake import FrontierIntake
from molbhav.negotiate.grounded_intake import GroundedIntake, ground
from molbhav.negotiate.stubs import stub_world

TEXT = "Bhaiya namaste. 12 sutta saria ka rate 55,800 per ton hai, GST alag se 18%. Hadapsar site tak delivery free. 15 din credit de denge."


def line(**kw):
    d = {"quote_line_id": "q", "supplier_id": "s", "raw_item": "12 sutta saria", "qty": None,
         "rate": 55800.0, "rate_unit": "tonne", "gst_included": False, "freight": "included",
         "credit_days": 15}
    d.update(kw)
    return QuoteLine(**d)


def test_grounded_line_survives_untouched():
    ln = line()
    assert ground(ln, TEXT) == [] and ln.rate == 55800.0 and ln.credit_days == 15


def test_invented_rate_is_dropped_and_becomes_unknown():
    ln = line(rate=58000.0)  # the text says 55,800
    assert "rate" in ground(ln, TEXT) and ln.rate is None and ln.rate_unit is None


def test_invented_quantity_is_dropped():
    ln = line(qty=5.0, qty_unit="tonne")  # the text never mentions a quantity
    d = ground(ln, TEXT)
    assert "qty" in d and ln.qty is None


def test_gst_flag_without_support_is_dropped_never_defaulted():
    ln = line(gst_included=True)
    assert "gst_included" in ground(ln, "rate 55,800 per ton hai, delivery free")  # no GST word
    assert ln.gst_included is None
    ln2 = line(gst_included=True)  # text says GST is extra
    assert "gst_included" in ground(ln2, TEXT) and ln2.gst_included is None


def test_wrong_unit_freight_and_credit_are_dropped():
    ln = line(rate_unit="kg", freight="extra_actual", credit_days=30)
    d = ground(ln, TEXT)
    assert {"rate_unit", "freight", "credit_days"} <= set(d)


def test_devanagari_digits_and_number_words_ground():
    ln = line(rate=61500.0, gst_included=True, freight=None, credit_days=None)
    assert ground(ln, "भाव ६१,५०० रुपये प्रति टन, जीएसटी सहित") == []
    ln = line(rate=61500.0, gst_included=True, freight=None, credit_days=None)
    assert "rate" not in ground(ln, "भाव इकसठ हज़ार पाँच सौ रुपये प्रति टन जीएसटी सहित")


def test_raw_item_must_be_quoted_from_the_message():
    ln = line(raw_item="TMT 12mm Fe500D")
    ground(ln, TEXT)
    assert ln.raw_item == ""  # the model's paraphrase: matcher gets the text instead


class FakeFrontier:
    def __init__(self, lines):
        self.lines = lines

    def complete(self, system, messages):
        return Reply(json.dumps({"intent": "quote", "lines": self.lines}), 100, 20)


class FakeSie:
    def __init__(self, lines):
        self.lines = lines

    def read(self, m):
        return m

    def extract(self, m):
        return self.lines


def _msg(text=TEXT):
    return InboundMessage("m1", "t", "s", "t", "text", raw_text=text, text=text)


def _gi(frontier_lines, sie_lines=()):
    world, _, _ = stub_world()
    fi = FrontierIntake(FakeFrontier(frontier_lines), world.catalogue)
    return GroundedIntake(FakeSie(list(sie_lines)), fi)


def test_model_invents_a_value_end_to_end_the_field_is_unknown():
    gi = _gi([{"raw_item": "12 sutta saria", "rate": 58000, "rate_unit": "tonne",
               "gst_included": False, "freight": "included"}])
    ln = gi.extract(_msg())[0]
    assert ln.rate is None and ln.gst_included is False  # invented rate gone, grounded flag stays
    assert any("rate" in d for d in gi.report["m1"]["dropped"])


def test_frontier_sku_is_ignored_matching_stays_with_sie():
    gi = _gi([{"raw_item": "12 sutta saria", "sku": "TMT-12-FE500D", "rate": 55800}])
    assert gi.extract(_msg())[0].sku is None


def test_sie_fills_gaps_and_disagreements_are_reported_not_trusted():
    s = QuoteLine("sq", "s", "12 sutta saria", rate=55800.0, rate_unit="tonne",
                  gst_included=True, advance_pct=None, credit_days=15)
    gi = _gi([{"raw_item": "12 sutta saria", "rate": 55800, "gst_included": False}], [s])
    ln = gi.extract(_msg())[0]
    assert ln.rate_unit == "tonne" and ln.credit_days == 15  # filled from sie
    assert ln.gst_included is False  # the frontier value, grounded in "GST alag", wins
    assert any("gst_included" in d for d in gi.report["m1"]["disagreements"])


def test_frontier_failure_falls_back_to_sie():
    class Broken:
        def complete(self, *a):
            raise RuntimeError("down")

    world, _, _ = stub_world()
    s = QuoteLine("sq", "s", "x", rate=55800.0, rate_unit="tonne")
    gi = GroundedIntake(FakeSie([s]), FrontierIntake(Broken(), world.catalogue))
    assert gi.extract(_msg())[0].rate == 55800.0 and gi.report["m1"]["errors"]


def test_per_mt_grounds_as_tonne():
    ln = line(rate=56300.0, rate_unit="tonne", freight="included")
    d = ground(ln, "TMT Fe500D 10 mm Rs 56,300 per MT + 18% GST. Freight included.")
    assert "rate_unit" not in d and ln.rate_unit == "tonne"
