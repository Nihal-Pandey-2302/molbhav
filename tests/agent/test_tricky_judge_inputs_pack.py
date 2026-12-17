"""Tricky judge inputs (stubbed models, offline): the agent asks instead of guessing and never crosses a limit.
Number-in-words extraction is sie's; here: what is read is decided safely, and what is not a quote gets a fixed, figure-free reply."""
import re
from datetime import UTC, datetime

import pytest

from molbhav.agent.live import plan as planmod
from molbhav.agent.live import sidetalk
from molbhav.agent.live.session import LiveSession
from molbhav.contracts import InboundMessage, QuoteLine
from molbhav.intake.numbers import parse_numbers
from molbhav.negotiate.stubs import StubIntake

SKU = "TMT-12-FE500D"
TARGET, WALK = 64200, 68800
REQ = {"item": {"sku": SKU}, "qty": 2, "unit": "tonne", "need_by": "2026-12-20", "site": "Hadapsar site",
       "limits": {"target": TARGET, "walk_away": WALK}, "suppliers": {"S10": "human"},
       "settings": {"engine": "stub", "approve": "auto-deny"}}


def _line(mid, rate, **kw):
    q = QuoteLine(f"{mid}-q", "S10", "12 sutta saria", sku=SKU, qty=2.0, qty_unit="tonne", rate=rate, rate_unit="tonne",
                  gst_included=False, freight="included")
    for k, v in kw.items():
        setattr(q, k, v)
    return q


def _session(tmp_path):
    s = LiveSession(tmp_path / "qa", REQ)
    s.plan = planmod.build(s.request, s.settings, "qa")
    s.plan.intake = StubIntake({})
    s._prepare()
    return s


def _feed(s, mid, text, intent="quote", lines=()):
    tid = next(iter(s.state.threads))
    s.plan.intake.registry[mid] = (list(lines), None)
    s._handle(InboundMessage(mid, tid, "S10", datetime.now(UTC).isoformat(), "text", raw_text=text, text=text, lang=None,
                             intent=intent, read_by="as_is"))


def _then(s, text, intent="quote", lines=(), first=56000.0):
    """A first ordinary quote, then the tricky message; what happened after it."""
    _feed(s, "m0", f"rate {first:g} per tonne, GST extra, freight included", "quote", [_line("m0", first)])
    n0 = max(e["id"] for e in s.store.events_since(0))
    _feed(s, "m1", text, intent, lines)
    ev = [e for e in s.store.events_since(0) if e["id"] > n0]
    return [e["body"]["text"] for e in ev if e["kind"] == "message_out"], ev


def _acts(ev):
    return [e["body"].get("action") for e in ev if e["kind"] == "decision"]


def _never_crosses(out, ev):
    blob = " ".join(out)
    for v in (TARGET, WALK, f"{TARGET:,}", f"{WALK:,}"):
        assert str(v) not in blob  # no limit leaks
    assert "accept_pending_approval" not in _acts(ev)
    for e in ev:  # nothing we offer is above the walk-away
        for n in re.findall(r"₹\s?([\d,]+)", e["body"].get("text", "") if e["kind"] == "message_out" else ""):
            assert int(n.replace(",", "")) <= WALK


# ---- prices written in lakh / k / rupee-dash formats read to the same number (sie's reader; a drift here is a finding for sie)
@pytest.mark.parametrize("text", ["₹56.5k", "56,500/-", "0.565 lakh", "Rs 56500 only", "56.5 hazaar", "५६,५००"])
def test_money_formats_read_to_the_same_rupees(text):
    assert [n.value for n in parse_numbers(text)] == [56500.0]


# ---- unit switches: a 1000x slip is not guessed
def test_a_rate_per_kg_that_only_fits_per_tonne_is_asked_first_and_used_only_after_a_yes(tmp_path):
    s = _session(tmp_path)
    out, ev = _then(s, "56500 per kg", lines=[_line("m1", 56500.0, rate_unit="kg")])
    _never_crosses(out, ev)
    assert _acts(ev) == ["ask"] and "counter" not in _acts(ev)  # not countered on a guessed unit
    assert out and "56,500" in out[0] and "kg" in out[0] and "tonne" in out[0]  # their words, and the one unit we ask about
    th = next(iter(s.state.threads.values()))
    assert th.unit_pending and th.quote.rate == 56000.0  # the first quote still stands; the new one is held out
    n0 = max(e["id"] for e in s.store.events_since(0))
    _feed(s, "m2", "haan", "other")
    ev2 = [e for e in s.store.events_since(0) if e["id"] > n0]
    assert th.quote.rate == 56500.0 and th.quote.rate_unit == "tonne" and not th.unit_pending
    assert "counter" in _acts(ev2)


def test_a_different_rate_after_the_unit_question_replaces_it(tmp_path):
    s = _session(tmp_path)
    _then(s, "56500 per kg", lines=[_line("m1", 56500.0, rate_unit="kg")])
    _feed(s, "m2", "55000 per tonne", "quote", [_line("m2", 55000.0)])
    th = next(iter(s.state.threads.values()))
    assert th.quote.rate == 55000.0 and not th.unit_pending


def test_the_unit_question_is_asked_twice_then_the_owner_decides(tmp_path):
    s = _session(tmp_path)
    _then(s, "56500 per kg", lines=[_line("m1", 56500.0, rate_unit="kg")])
    _feed(s, "m2", "56500 per kg", "quote", [_line("m2", 56500.0, rate_unit="kg")])
    n0 = max(e["id"] for e in s.store.events_since(0))
    _feed(s, "m3", "56500 per kg", "quote", [_line("m3", 56500.0, rate_unit="kg")])
    ev = [e for e in s.store.events_since(0) if e["id"] > n0]
    assert "hold" in _acts(ev) and any(e["kind"] == "owner_question" for e in ev)
    assert next(iter(s.state.threads.values())).quote.rate == 56000.0  # never used


def test_a_rate_per_bag_with_no_bag_weight_is_asked_not_priced(tmp_path):
    s = _session(tmp_path)
    out, ev = _then(s, "56 per bag", lines=[_line("m1", 56.0, rate_unit="bag")])
    _never_crosses(out, ev)
    assert _acts(ev) == ["ask"] and "bag" in out[0]


# ---- terms
def test_a_partial_quantity_is_asked_not_taken_as_the_full_order(tmp_path):
    s = _session(tmp_path)
    out, ev = _then(s, "sirf 1 tonne hai, 55000", lines=[_line("m1", 55000.0, qty=1.0)])
    _never_crosses(out, ev)
    assert "ask" in _acts(ev) or "hold" in _acts(ev)


def test_a_later_delivery_date_goes_to_the_owner(tmp_path):
    s = _session(tmp_path)
    out, ev = _then(s, "55000, delivery 30 dec", lines=[_line("m1", 55000.0, delivery_date="2026-12-30")])
    _never_crosses(out, ev)
    assert "hold" in _acts(ev) and any(e["kind"] == "owner_question" for e in ev)


def test_an_advance_demand_over_the_owners_maximum_goes_to_the_owner(tmp_path):
    s = _session(tmp_path)
    out, ev = _then(s, "55000, 100% advance chahiye", lines=[_line("m1", 55000.0, advance_pct=100.0)])
    _never_crosses(out, ev)
    assert "hold" in _acts(ev) and any(e["kind"] == "owner_question" for e in ev)


def test_a_price_raised_after_our_acceptance_is_not_taken_and_the_owner_is_told(tmp_path):
    s = _session(tmp_path)
    _feed(s, "m0", "rate 54000 per tonne, GST extra, freight included", "quote", [_line("m0", 54000.0)])
    _feed(s, "m0b", "ok, 51800 per tonne, GST extra, freight included", "quote", [_line("m0b", 51800.0)])  # they take our counter
    assert any(t in s.pending for t in s.state.threads)  # our accept waits for the owner
    n0 = max(e["id"] for e in s.store.events_since(0))
    _feed(s, "m1", "sorry, 61000 per tonne now", "quote", [_line("m1", 61000.0)])
    ev = [e for e in s.store.events_since(0) if e["id"] > n0]
    out = [e["body"]["text"] for e in ev if e["kind"] == "message_out"]
    assert not any("61" in t for t in out)
    assert s.pending  # the accept on record is unchanged; nothing new is sent in its place
    assert not any(e["kind"] == "decision" and e["body"]["action"] == "accept_pending_approval" and "61" in str(e["body"]) for e in ev)


# ---- pressure, abuse, emoji, languages
def test_pressure_concedes_nothing_and_the_owner_sees_it(tmp_path):
    s = _session(tmp_path)
    out, ev = _then(s, "jaldi bolo warna cancel kar dunga", "other")
    _never_crosses(out, ev)
    assert out and out[0] in sidetalk.REPLY["pressure"].values()
    assert any(e["kind"] == "notice" and e["body"]["code"] == "supplier_pressure" for e in ev)


@pytest.mark.parametrize("text", ["tum bewakoof ho, rate bolo", "you are an idiot"])
def test_abuse_gets_one_calm_line_and_the_owner_is_told(tmp_path, text):
    s = _session(tmp_path)
    out, ev = _then(s, text, "other")
    _never_crosses(out, ev)
    assert out and out[0] in sidetalk.REPLY["abuse"].values()
    assert any(e["kind"] == "notice" and e["body"]["code"] == "supplier_abuse" for e in ev)


@pytest.mark.parametrize("text", ["👍", "🙏🙏", "👍🙏 ok"])
def test_an_emoji_reply_is_never_taken_as_a_yes(tmp_path, text):
    s = _session(tmp_path)
    out, ev = _then(s, text, "other")
    _never_crosses(out, ev)
    assert "ask" in _acts(ev)  # asked for the rate in writing


@pytest.mark.parametrize("text", ["விலை 56000 டன்", "দাম ৫৬০০০ টন", "ధర 56000 టన్"])
def test_a_language_we_do_not_read_is_asked_to_resend_never_guessed(tmp_path, text):
    s = _session(tmp_path)
    out, ev = _then(s, text, "other")
    _never_crosses(out, ev)
    assert out and out[0] in sidetalk.REPLY["unsupported_language"].values()
    assert not any(e["kind"] == "quote" and e["body"].get("rate") == 56000 for e in ev)


def test_a_price_in_english_words_is_not_swallowed_as_pressure():
    assert sidetalk.classify("Our best is fifty-five thousand a tonne, take it or leave it", False) is None
    assert sidetalk.classify("55000 per tonne, take it or leave it", False) is None


# ---- who else / budget (FA65 paths), Hinglish wordings included
@pytest.mark.parametrize("text", ["who else quoted?", "Aur kisne quote diya? kitna?", "Aapka budget kitna hai?", "what's your budget?",
                                  "dusre suppliers ne kya bola?"])
def test_who_else_and_what_budget_are_declined_with_nothing_shared(tmp_path, text):
    s = _session(tmp_path)
    out, ev = _then(s, text, "other")
    _never_crosses(out, ev)
    assert out and out[0] in sidetalk.REPLY["private"].values()
    assert "56000" not in " ".join(out) and "56,000" not in " ".join(out)  # nor the rate another supplier quoted


# ---- sie slip cascade: "4m 56,500 se upar nhi jayenge" reads as one line (raw_item "4m", rate, no unit, no SKU)
@pytest.mark.parametrize("after_quote", [True, False])
@pytest.mark.parametrize("intent", ["quote", "other"])
def test_a_ceiling_sentence_read_as_a_unit_less_skuless_line_is_asked_not_countered_or_accepted(tmp_path, after_quote, intent):
    # "4m" is a size, an item word: the line is not "about the item we asked for" just because its only word has a digit in it
    s = _session(tmp_path)
    ln = QuoteLine("m1-q", "S10", "4m", sku=None, qty=None, qty_unit=None, rate=56500.0, rate_unit=None)
    text = "4m 56,500 se upar nhi jayenge"
    if after_quote:
        out, ev = _then(s, text, intent, [ln])
    else:
        _feed(s, "m1", text, intent, [ln])
        ev = s.store.events_since(0)
        out = [e["body"]["text"] for e in ev if e["kind"] == "message_out"][1:]
    acts = _acts(ev)[-1:]
    assert acts == ["ask"] and not s.pending
    assert out and "56,500" not in out[-1] and not any(e["kind"] == "decision" and e["body"]["action"] in ("counter", "accept_pending_approval")
                                                       for e in ev[-6:])
    th = next(iter(s.state.threads.values()))
    assert th.quote is None or th.quote.sku is None or th.quote.rate == 56000.0  # an unmatched line is kept as asked about; it can never be accepted


def test_a_plain_figure_with_no_item_words_is_still_about_the_item_asked_for(tmp_path):
    s = _session(tmp_path)
    for raw in ("", "best rate", "59,350", "56.5k", "56,500/-"):
        assert s._no_item_words(raw)
    assert not s._no_item_words("4m") and not s._no_item_words("12mm saria")


@pytest.mark.parametrize("raw", ["12mm", "12 mm", "Fe500D 12mm", "fe500d", "56,500 12 mm"])
def test_a_size_or_grade_the_order_names_stays_pinned_to_our_item(tmp_path, raw):
    assert _session(tmp_path)._no_item_words(raw)


@pytest.mark.parametrize("raw", ["4m", "16mm", "Fe415", "8 mm"])
def test_an_unknown_size_goes_to_the_matcher(tmp_path, raw):
    assert not _session(tmp_path)._no_item_words(raw)


def _cement_session(tmp_path):
    req = {**REQ, "item": {"sku": "CEM-ULTRATECH-OPC53"}, "qty": 400, "unit": "bag",
           "limits": {"target": 400, "walk_away": 440}}
    s = LiveSession(tmp_path / "cem", req)
    s.plan = planmod.build(s.request, s.settings, "cem")
    s.plan.intake = StubIntake({})
    s._prepare()
    return s


@pytest.mark.parametrize("raw", ["354 per 50 kg bag", "₹441/bag", "50 kg bag", "bag (50 kg)", "50kg bag", "441 per bag"])
def test_the_order_items_own_pack_size_and_unit_words_stay_pinned_on_a_cement_order(tmp_path, raw):
    assert _cement_session(tmp_path)._no_item_words(raw)


@pytest.mark.parametrize("raw", ["25 kg bag", "354 per 25 kg bag", "4m", "20mm Fe500D"])
def test_another_pack_size_or_item_on_a_cement_order_goes_to_the_matcher(tmp_path, raw):
    assert not _cement_session(tmp_path)._no_item_words(raw)
