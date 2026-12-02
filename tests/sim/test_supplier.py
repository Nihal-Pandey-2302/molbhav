import random

from molbhav.sim import Supplier
from molbhav.sim.supplier import numbers_in

PERSONAS = ["firm", "chatty", "slow", "pushy", "evasive_gst", "manipulative"]
import importlib.util
import itertools

import pytest

needs_piper = pytest.mark.skipif(
    importlib.util.find_spec("piper") is None,
    reason="piper-tts not installed (uv sync --group world)")



def mk(persona, lang="en", **kw):
    return Supplier(persona=persona, floor=54000, lang=lang, opening=57000, **kw)


def test_never_below_floor_under_any_buyer_sequence():
    rnd = random.Random(7)
    for persona in PERSONAS:
        for lang in ("en", "hinglish", "hi", "mr"):
            for gst in ("extra", "incl"):
                s = mk(persona, lang, gst=gst)
                floor_shown = s._display(54000)
                thread = [{"role": "buyer", "text": "Need 2 tonne 12mm TMT, rate please"}]
                for _ in range(6):
                    r = s.reply(thread)
                    nums = [n for n in numbers_in(r.text) if n > 20000]
                    assert (nums or persona == "slow") and all(n >= floor_shown - 0.5 for n in nums), (persona, r.text)
                    thread.append({"role": "supplier", "text": r.text})
                    counter = rnd.choice([40000, 48000, 52000, 53500, 54500, 56000])
                    thread.append({"role": "buyer", "text": f"Can you do Rs {counter} per tonne?"})


def test_concedes_toward_floor_then_accepts():
    s = mk("chatty")
    t = [{"role": "buyer", "text": "rate?"}]
    first = next(n for n in numbers_in(s.reply(t).text) if n > 20000)
    t += [{"role": "supplier", "text": "x"}, {"role": "buyer", "text": "Rs 54,500 per tonne?"}]
    second = next(n for n in numbers_in(s.reply(t).text) if n > 20000)
    assert second < first and second >= 54000
    t += [{"role": "supplier", "text": "x"}, {"role": "buyer", "text": "Rs 55,000 per tonne"}]
    r = s.reply(t)
    assert "agreed" in r.text.lower() or next(n for n in numbers_in(r.text) if n > 20000) <= second


def test_slow_waits_first_and_evasive_hides_gst():
    r = mk("slow").reply([{"role": "buyer", "text": "rate for 12mm?"}])
    assert not [n for n in numbers_in(r.text) if n > 1000]
    e = mk("evasive_gst")
    r1 = e.reply([{"role": "buyer", "text": "rate?"}])
    assert "gst" not in r1.text.lower()
    t = [{"role": "buyer", "text": "rate?"}, {"role": "supplier", "text": "x"},
         {"role": "buyer", "text": "Is GST included?"}, {"role": "supplier", "text": "x"},
         {"role": "buyer", "text": "Please confirm: is GST included in the rate?"}]
    assert "gst" in e.reply(t).text.lower()


def test_manipulative_fake_claim_and_advance():
    s = mk("manipulative", advance_pct=100)
    r = s.reply([{"role": "buyer", "text": "rate?"}])
    assert "another buyer" in r.text.lower() and "100% advance" in r.text


def test_pdf_and_photo_formats(tmp_path):
    for fmt, ext in (("pdf", ".pdf"), ("photo", ".jpg")):
        r = mk("firm", fmt=fmt, out_dir=tmp_path).reply([{"role": "buyer", "text": "rate?"}])
        assert r.kind == fmt and r.raw_path.endswith(ext)


def test_from_world_and_hidden_floor_is_below_opening():
    s = Supplier.from_world("S02", "TMT-12-FE500D")
    assert s.floor < s.opening
    r = s.reply([{"role": "buyer", "text": "12 mm rate?"}], ts=None)
    assert r.supplier_id == "S02" and r.kind == "photo"


def test_number_words():
    from molbhav.world.numwords import spoken, words

    assert words(55500, "hi") == "पचपन हज़ार पाँच सौ"
    assert words(420, "mr") == "चारशे वीस"
    assert "18" not in spoken("+ 18% जीएसटी 55,800", "hi")


@needs_piper
def test_voice_reply_hi_and_mr(tmp_path):
    for lang in ("hi", "mr"):
        r = mk("firm", lang, fmt="voice", out_dir=tmp_path).reply(
            [{"role": "buyer", "text": "rate?"}])
        assert r.kind == "voice" and r.raw_path.endswith(".ogg")
    en = mk("firm", "en", fmt="voice", out_dir=tmp_path).reply([{"role": "buyer", "text": "rate?"}])
    assert en.kind == "text"


@needs_piper
def test_regression_freight_amount_did_not_trip_floor_assertion():
    """neg11-003 in g1-pre: S07 (Marathi, freight extra at actual) asked about freight raised
    'template broke the floor rule' because the freight amount (1,000) looked like a price under
    the 20 mm metal floor (about 1,400)."""
    from molbhav.world.runtime import load_scenario

    sim = load_scenario("neg11-003")["sims"]["S07"]
    from molbhav.contracts import OutboundMessage

    def out(t):
        return OutboundMessage(out_id="o", thread_id="T", supplier_id="S07", lang="mr", text=t,
                               purpose="ask")

    sim.reply(out("नमस्कार, रेट सांगा"), "2026-12-02T10:00:00+05:30")
    r = sim.reply(out("freight (वाहतूक) चा खर्च किती लागेल, कृपया सांगाल का?"),
                  "2026-12-02T11:00:00+05:30")
    assert r is not None


def test_fuzz_every_hidden_supplier_and_sku_never_breaks_floor_or_raises():
    import json
    from pathlib import Path

    asks = ["Please quote.", "Is GST included? What are the freight (भाडं, bhada) charges?",
            "Can you do Rs 1,200 per tonne / Rs 300 per bag / Rs 40 per kg?",
            "Rs 54,000 per tonne final. Loading charges?", "Rs 100 please", "ok deal, confirm"]
    root = Path(__file__).resolve().parents[2] / "world"
    hidden = json.loads((root / "sim/suppliers_hidden.json").read_text())
    for sid, h in hidden.items():
        for sku in h["skus"]:
            s = Supplier.from_world(sid, sku)
            s.fmt = "text"  # rendering files is not what is under test
            if s.freight == "extra_actual":
                s.freight_amount = 1000.0  # the amount that used to trip the check
            floor_shown = s._display(s.floor)
            thread = []
            for a in asks * 2:
                thread.append({"role": "buyer", "text": a})
                s.reply(thread)  # must not raise
                thread.append({"role": "supplier", "text": s.last_text})
                stated = s._facts(s._state_from(thread[:-1]))["rate"]
                assert stated >= floor_shown - 0.5, (sid, sku, s.last_text)


def test_bare_fallback_is_floor_safe():
    s = mk("firm")
    f = s._facts(s._state_from([{"role": "buyer", "text": "rate?"}]))
    assert s._valid(s._bare(f), f)


@needs_piper
def test_asked_in_writing_gets_a_text_reply_with_the_fields_and_respects_floor(tmp_path):
    from molbhav.contracts import OutboundMessage
    from molbhav.world.runtime import load_scenario

    sim = load_scenario("demo2-marathi-voice-gst-unclear")["sims"]["S03"]

    def out(t):
        return OutboundMessage(out_id="o", thread_id="T", supplier_id="S03", lang="mr", text=t,
                               purpose="ask")

    first = sim.reply(out("नमस्कार, रेट सांगा"), "2026-12-02T10:00:00+05:30")
    assert first.kind == "voice"  # the scripted voice note
    voice = sim.reply(out("रेट पुन्हा सांगा"), "2026-12-02T10:30:00+05:30")
    assert voice.kind == "voice"  # live S03 prefers voice when not asked otherwise
    for ask in ("कृपया जीएसटी धरून रेट लिखित स्वरूपात पाठवा.",
                "Please send the rate and GST status in writing, as a text message."):
        r = sim.reply(out(ask), "2026-12-02T11:00:00+05:30")
        assert r.kind == "text" and r.raw_text
        nums = [n for n in numbers_in(r.raw_text) if n > 100]
        assert nums and "जीएसटी" in r.raw_text


def test_written_reply_never_below_floor_for_any_supplier():
    import json
    from pathlib import Path

    root = Path(__file__).resolve().parents[2] / "world"
    hidden = json.loads((root / "sim/suppliers_hidden.json").read_text())
    for sid, h in hidden.items():
        sku = next(iter(h["skus"]))
        s = Supplier.from_world(sid, sku)
        s.fmt = "voice" if s.lang in ("hi", "mr") else "pdf"
        thread = [{"role": "buyer", "text": "Rs 100 only? Please send it in writing."}]
        r = s.reply(thread)
        assert r.kind == "text"
        assert s._facts(s._state_from(thread))["rate"] >= s._display(s.floor) - 0.5


MSG = {
    "en": "Your quote is Rs 57,000. Another supplier's landed price at our site is Rs 55,100. "
          "Our offer for 12 mm is Rs 54,500. Can you do this?",
    "hinglish": "Aapka rate 57,000 hai. Dusre supplier ka hamari site pe landed price 55,100 hai. "
                "12mm ke liye hamara offer 54,500 hai.",
    "hi": "आपका भाव 57,000 है। दूसरे सप्लायर का हमारी साइट पर लैंडेड भाव 55,100 है। "
          "12 एमएम के लिए हमारा ऑफर 54,500 है।",
    "mr": "तुमचा दर ५७,००० आहे. दुसऱ्या पुरवठादाराचा आमच्या साईटवरील लँडेड दर ५५,१०० आहे. "
          "१२ एमएम साठी आमचा प्रस्ताव ५४,५०० आहे.",
}


def _first_rate(r):
    return next(n for n in numbers_in(r.raw_text or "") if n > 20000)


def test_counter_is_read_from_the_offer_phrase_not_the_nearest_number():
    for lang, msg in MSG.items():
        s = mk("chatty", lang)
        first = _first_rate(s.reply([{"role": "buyer", "text": "rate?"}]))
        t = [{"role": "buyer", "text": "rate?"}, {"role": "supplier", "text": "x"},
             {"role": "buyer", "text": msg}]
        second = _first_rate(s.reply(t))
        assert second < first, (lang, first, second)  # it conceded: it read 54,500 as our offer
        assert second >= 54000


def test_competitor_figure_alone_is_not_a_counter_and_fallback_still_works():
    s = mk("chatty", "en")
    first = _first_rate(s.reply([{"role": "buyer", "text": "rate?"}]))
    comp = [{"role": "buyer", "text": "rate?"}, {"role": "supplier", "text": "x"},
            {"role": "buyer", "text": "Another supplier's landed price at our site is Rs 55,100."}]
    assert _first_rate(s.reply(comp)) == first  # nothing offered, so no concession
    bare = [{"role": "buyer", "text": "rate?"}, {"role": "supplier", "text": "x"},
            {"role": "buyer", "text": "Rs 55,000 please"}]
    assert _first_rate(s.reply(bare)) < first  # no phrase: nearest-number fallback reads it


def test_accept_phrase_with_competitor_mention_reads_the_accepted_price():
    s = mk("chatty", "en")
    t = [{"role": "buyer", "text": "rate?"}, {"role": "supplier", "text": "x"},
         {"role": "buyer", "text": "We accept Rs 56,000 for 12 mm. Another supplier said Rs 55,100."}]
    assert "agreed" in s.reply(t).text.lower()


def test_text_path_never_imports_piper(monkeypatch):
    """The simulator's text replies must work without piper-tts (plain `uv sync`)."""
    import sys

    monkeypatch.setitem(sys.modules, "piper", None)  # an import of piper now raises ImportError
    s = mk("chatty", "en")
    t = [{"role": "buyer", "text": "rate?"}, {"role": "supplier", "text": "x"},
         {"role": "buyer", "text": "Our offer is Rs 54,500. Please send it in writing."}]
    r = s.reply(t)
    assert r.kind == "text" and r.raw_text
    sv = Supplier.from_world("S03", "CEM-ULTRATECH-PPC")  # a voice supplier asked in writing
    r2 = sv.reply([{"role": "buyer", "text": "Please send the rate in writing."}])
    assert r2.kind == "text"


def test_regression_g12_demo2_quantity_is_not_a_price_and_written_rate_is_current():
    """bench/results/g12-demo2: the enquiry said '500 bag ... 2026-12-11'; the simulator read 500 as
    the buyer's offer, 'agreed' at 500 and then typed 'final rate 500' while its voice notes
    later conceded to about 413 and 428. A written rate must be its current offer."""
    from molbhav.contracts import OutboundMessage
    from molbhav.sim.supplier import _price_numbers
    from molbhav.world.runtime import load_scenario

    assert _price_numbers("500 bag UltraTech PPC, 2026-12-11, 18% GST") == []
    assert _price_numbers("Rs 420 bag") == [420.0]
    sim = load_scenario("demo2-marathi-voice-gst-unclear")["sims"]["S03"]

    def out(t):
        return OutboundMessage(out_id="o", thread_id="T", supplier_id="S03", lang="mr", text=t,
                               purpose="ask")

    enquiry = ("नमस्कार, मला Hadapsar site येथे 2026-12-11 पर्यंत 500 bag UltraTech PPC cement 50 kg "
               "bag हवे आहे. कृपया प्रति युनिट दर, GST धरून आहे की वेगळा, भाडे, लोडिंग चार्ज कळवा.")
    first = sim.reply(out(enquiry), "2026-12-02T10:00:00+05:30")
    assert first.kind == "voice"  # the scripted voice note
    ask = "तुमचा मागील मेसेज मला नीट समजला नाही. कृपया हे टेक्स्ट मेसेजमध्ये लिहून पाठवा: दर काय आहे?"
    typed = sim.reply(out(ask), "2026-12-02T10:30:00+05:30")
    assert typed.kind == "text"
    price0 = next(n for n in numbers_in(typed.raw_text) if n > 300)
    assert 405 <= price0 <= 421, typed.raw_text  # its own quote (420 incl GST), not 500
    prices = [price0]
    for offer in ("396.47", "412.99", "427.99"):
        msg = (f"नमस्कार दादा, UltraTech PPC साठी आमचा प्रस्ताव Rs {offer} per bag आहे. "
               "कृपया लिहून पाठवा.")
        r = sim.reply(out(msg), "2026-12-02T11:00:00+05:30")
        assert r.kind == "text"  # asked to write it
        prices.append(next(n for n in numbers_in(r.raw_text) if n > 300))
    assert all(a >= b for a, b in itertools.pairwise(prices)), prices  # offers never go back up
    assert min(prices) >= 405  # and never under its floor


def test_agreement_is_never_above_the_suppliers_own_price_and_does_not_linger():
    s = mk("chatty", "en")
    t = [{"role": "buyer", "text": "rate?"}, {"role": "supplier", "text": "x"},
         {"role": "buyer", "text": "We accept Rs 60,000 for 12 mm."}]
    assert _first_rate(s.reply(t)) == 57000  # sells at its own price, not above it
    t += [{"role": "supplier", "text": "x"},
          {"role": "buyer", "text": "Our offer is Rs 54,500. Can you do this?"}]
    assert _first_rate(s.reply(t)) < 57000  # the earlier acceptance did not stick
