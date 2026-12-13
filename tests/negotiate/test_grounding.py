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


# ---- grounding by input type (DECISIONS 05:30)
from molbhav.negotiate.grounded_intake import (
    digit_stream,
    ground_lenient,
    is_image_input,
    lenient,
)

GARBLED = "ज्गदम्ब आयरन TMT 12 55,350 / टन जीएसटी एक्सट्रा फ्राइट एक्स्ट्रा"  # OCR: digits ok, words not


def _noisy_msg(kind="photo", text=GARBLED, path="/x/slip.jpg"):
    return InboundMessage("m1", "t", "s", "t", kind, raw_path=path, text=text)


def test_which_inputs_are_noisy_and_which_get_the_image():
    assert lenient(_noisy_msg("photo")) and is_image_input(_noisy_msg("photo"))
    assert lenient(_noisy_msg("voice", path="/x/a.ogg")) and not is_image_input(_noisy_msg("voice"))
    assert is_image_input(_noisy_msg("pdf", text="short ocr"))  # scanned: tiny text layer
    assert not lenient(_noisy_msg("pdf", text="x" * 400))  # text-layer PDF keeps full grounding
    assert not lenient(_noisy_msg("text"))


def test_digit_stream_has_digits_not_number_words():
    assert digit_stream("रेट ६१,५०० और 55,350.50 per ton, दो सौ") == [61500.0, 55350.5]


def test_noisy_numbers_are_grounded_against_digits_only():
    ln = line(rate=55350.0, rate_unit="tonne", gst_included=False, freight="extra_actual",
              credit_days=None)
    sie = line(rate=55350.0, rate_unit="tonne", gst_included=False, freight="extra_actual")
    assert ground_lenient(ln, GARBLED, sie) == []  # garbled words no longer cost correct fields
    bad = line(rate=58000.0, credit_days=None)  # invented: 58,000 is not in the digits
    assert "rate" in ground_lenient(bad, GARBLED, None)


def test_word_fields_survive_only_if_both_readers_agree():
    ln = line(rate=55350.0, rate_unit="tonne", gst_included=False, freight="included",
              credit_days=None)
    sie = line(rate=55350.0, rate_unit="kg", gst_included=False, freight=None, credit_days=None)
    d = ground_lenient(ln, GARBLED, sie)
    assert set(d) == {"rate_unit", "freight"} and ln.gst_included is False  # only GST agreed
    alone = line(rate=55350.0, rate_unit="tonne", gst_included=False, credit_days=None)
    assert "gst_included" in ground_lenient(alone, GARBLED, None)  # frontier alone: ask


class RecordingFrontier:
    def __init__(self, lines):
        self.lines, self.images = lines, []

    def complete(self, system, messages, images=None):
        self.images.append(images)
        return Reply(json.dumps({"intent": "quote", "lines": self.lines}), 100, 20)


def test_photo_goes_to_the_frontier_as_an_image_and_noisy_grounding_applies():
    world, _, _ = stub_world()
    rec = RecordingFrontier([{"raw_item": "TMT 12", "rate": 55350, "rate_unit": "tonne",
                              "gst_included": False, "freight": "extra_actual"}])
    s = QuoteLine("sq", "s", "TMT", rate=55350.0, rate_unit="tonne", gst_included=False,
                  freight="extra_actual")
    gi = GroundedIntake(FakeSie([s]), FrontierIntake(rec, world.catalogue))
    ln = gi.extract(_noisy_msg("photo"))[0]
    assert rec.images == [["/x/slip.jpg"]] and gi.report["m1"]["mode"] == "lenient"
    assert ln.rate == 55350.0 and ln.freight == "extra_actual" and gi.report["m1"]["image_read"]
    rec2 = RecordingFrontier([{"raw_item": "x", "rate": 55350}])
    gi2 = GroundedIntake(FakeSie([]), FrontierIntake(rec2, world.catalogue))
    gi2.extract(_msg())  # typed text: no image, strict mode
    assert rec2.images == [None] and gi2.report["m1"]["mode"] == "strict"


def test_voice_has_no_image_but_noisy_grounding():
    world, _, _ = stub_world()
    rec = RecordingFrontier([{"raw_item": "x", "rate": 55350, "gst_included": True}])
    gi = GroundedIntake(FakeSie([]), FrontierIntake(rec, world.catalogue))
    ln = gi.extract(_noisy_msg("voice", path="/x/a.ogg"))[0]
    assert rec.images == [None] and ln.rate == 55350.0 and ln.gst_included is None


def test_romanised_marathi_gst_and_freight_cues_ground():
    ln = line(rate=500.0, rate_unit="bag", gst_included=True, freight="included", credit_days=None)
    text = "UltraTech cha rate 500 rupaye prati bag ahe, hya rate madhe GST samavesh ahe. Bhade vegla."
    d = ground(ln, text.replace("Bhade vegla.", "Delivery free."))
    assert "gst_included" not in d and "freight" not in d
    ln2 = line(rate=500.0, rate_unit="bag", gst_included=False, freight="extra_actual",
               credit_days=None)
    assert ground(ln2, "rate 500 rupaye prati bag, GST vegla. Bhade vegla, jitna lagel.") == []


def test_dharla_grounds_as_gst_included():
    ln = line(rate=368.0, rate_unit="bag", gst_included=True, freight=None, credit_days=None)
    d = ground(ln, "Ho, rate madhe GST dharla aahe. rate 368 rupaye prati bag")
    assert "gst_included" not in d


def test_marathi_sah_means_gst_included_but_saha_six_does_not():
    ln = line(rate=500.0, rate_unit="bag", gst_included=True, freight=None, credit_days=None)
    assert "gst_included" not in ground(ln, "बॅगचा दर 500 रुपये प्रति बॅग आहे. हा दर GST सह आहे")
    ln2 = line(rate=500.0, rate_unit="bag", gst_included=True, freight=None, credit_days=None)
    assert "gst_included" in ground(ln2, "GST सहा टक्के, दर 500 रुपये प्रति बॅग")  # six percent


def test_parallel_extraction_overlaps_sies_rules_with_the_frontier_call():
    import time

    world, _, _ = stub_world()

    class SlowF:
        def complete(self, system, messages, images=None):
            from molbhav.agent.llm import Reply
            time.sleep(0.4)
            return Reply(json.dumps({"intent": "quote", "lines": [{"raw_item": "x"}]}), 1, 1)

    class SlowS(FakeSie):
        def extract(self, m):
            time.sleep(0.4)
            return self.lines

    m = InboundMessage("m", "t", "s", "t", "text", raw_text="rate 55,800 per ton", text="rate 55,800 per ton")
    seq = GroundedIntake(SlowS([]), FrontierIntake(SlowF(), world.catalogue))
    t = time.perf_counter()
    seq.extract(m)
    t_seq = time.perf_counter() - t
    par = GroundedIntake(SlowS([]), FrontierIntake(SlowF(), world.catalogue))
    par.parallel = True
    t = time.perf_counter()
    par.extract(m)
    t_par = time.perf_counter() - t
    assert t_seq >= 0.78 and t_par < 0.65
