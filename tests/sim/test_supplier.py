import random

from molbhav.sim import Supplier
from molbhav.sim.supplier import numbers_in

PERSONAS = ["firm", "chatty", "slow", "pushy", "evasive_gst", "manipulative"]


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


def test_voice_reply_hi_and_mr(tmp_path):
    for lang in ("hi", "mr"):
        r = mk("firm", lang, fmt="voice", out_dir=tmp_path).reply(
            [{"role": "buyer", "text": "rate?"}])
        assert r.kind == "voice" and r.raw_path.endswith(".ogg")
    en = mk("firm", "en", fmt="voice", out_dir=tmp_path).reply([{"role": "buyer", "text": "rate?"}])
    assert en.kind == "text"
