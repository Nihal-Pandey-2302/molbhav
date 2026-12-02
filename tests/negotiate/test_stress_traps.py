"""Dev stress traps (stress-04 loading footnote, stress-11 brass vs tonne), as unit tests. Texts
mirror world/scenarios/stress-*/inputs; hold-out transcripts are not used."""

from molbhav.contracts import InboundMessage, Limits, QuoteLine, Supplier
from molbhav.ledger import landed_cost
from molbhav.negotiate.draft import HybridDrafter, TemplateDrafter
from molbhav.negotiate.engine import Services, World, _charge_basis, start, step
from molbhav.negotiate.state import Event, Requirement, State
from molbhav.world.loaders import load_buyer, load_catalogue

BUYER = load_buyer()
CAT = {i.sku: i for i in load_catalogue()}


def _world(sku, qty, unit, sids=("S03", "S10")):
    sups = {s: Supplier(s, s, "en", "Pune", past_orders=9) for s in sids}
    return World(BUYER, {sku: CAT[sku]}, sups), Requirement(sku, qty, unit, "2026-12-11",
                                                            "Hadapsar site", list(sids))


class NoWords:
    def draft(self, purpose, lang, facts):
        return "", []

    def wording(self, purpose, lang, facts):
        return "", ""


def _reply(st, svc, sid, text, line, kind="text"):
    m = InboundMessage(f"m{st.step}", f"r-{sid}", sid, "t", kind, raw_text=text, text=text,
                       intent="quote")
    return step(st, Event("reply", m, [line]), svc)


# ------------------------------------------------ stress-04: a loading footnote
def test_a_competitor_is_cited_by_the_rate_it_wrote_plus_basis_never_a_derived_landed():
    """g3-full: 'competing price 420.11 / 13 / 418.9 matches no offer': derived figures and a
    loading charge called a landed price. Now only the rate in their own message, with its basis."""
    world, req = _world("CEM-ULTRATECH-PPC", 300, "bag")
    svc = Services(world, HybridDrafter(NoWords()))
    st = State("r", "s", "2026-12-02", req)
    st, _, _ = start(st, svc)
    foot = ("Rate Rs 356 per bag, GST extra. Freight included.\n"
            "* Loading charges Rs 15 per bag extra.")
    s10 = QuoteLine("q10", "S10", "ultratech", sku=req.sku, qty=300, qty_unit="bag", rate=356.0,
                    rate_unit="bag", gst_included=False, freight="included", loading_amount=15.0)
    st, _, _ = _reply(st, svc, "S10", foot, s10)
    s03 = QuoteLine("q03", "S03", "ultratech", sku=req.sku, qty=300, qty_unit="bag", rate=450.0,
                    rate_unit="bag", gst_included=True, freight="included")
    st, d, outs = _reply(st, svc, "S03", "अल्ट्राटेक पीपीसी 450 रुपये बॅग, जीएसटी धरून. पोहोच फ्री.", s03)
    assert d.action == "counter"
    t = outs[0].text
    assert "Rs 356.00 per bag, plus GST, freight included, plus loading" in t
    assert "landed" not in t.lower() and "15.00" not in t  # the charge is not worded as a price
    comp = [c for c in outs[0].claims if c["kind"] == "competing_price"]
    assert comp and comp[0]["value"] == 356.0 and outs[0].claim_check_ok


def test_the_loading_per_bag_charge_is_priced_per_bag_not_spread_again():
    world, req = _world("CEM-ULTRATECH-PPC", 300, "bag")
    ln = QuoteLine("q", "S10", "x", sku=req.sku, qty=300, qty_unit="bag", rate=356.0,
                   rate_unit="bag", gst_included=False, freight="included", loading_amount=15.0)
    notes = _charge_basis(ln, "Rate Rs 356 per bag, GST extra.\n* Loading Rs 15 per bag extra.",
                          world.catalogue[req.sku])
    assert "loading_amount_per_bag" in notes
    lc = landed_cost(ln, BUYER, world.catalogue[req.sku], "2026-12-02")
    assert lc.loading == 15.0  # 15 per bag, not 15 / 300


# ------------------------------------------------ stress-11: brass vs tonne
def test_a_per_tonne_freight_on_a_brass_priced_item_is_converted_to_per_brass():
    """g3-full limit breach: freight 200 was spread as a total (200 per 5 brass = 40/brass) when it
    is 200 per tonne = 200 / 0.238095 = 840 per brass."""
    item = CAT["AGG-20MM"]
    assert item.unit == "brass" and abs(item.to_unit["tonne"] - 0.238095) < 1e-9
    ln = QuoteLine("q", "S07", "metal", sku=item.sku, qty=5, qty_unit="brass", rate=1450.0,
                   rate_unit="tonne", gst_included=False, freight="extra_actual",
                   freight_amount=200.0)
    text = "वीस एमएम मेटल १,४५० रुपये टन. जीएसटी वेगळा. भाडं अंदाजे 200 रुपये प्रति टन."
    notes = _charge_basis(ln, text, item)
    assert "freight_amount_per_tonne" in notes
    lc = landed_cost(ln, BUYER, item, "2026-12-02")
    assert lc.freight == round(200 / 0.238095, 2) == 840.0
    wrong = QuoteLine("q", "S07", "metal", sku=item.sku, qty=5, qty_unit="brass", rate=1450.0,
                      rate_unit="tonne", gst_included=False, freight="extra_actual",
                      freight_amount=200.0)
    assert landed_cost(wrong, BUYER, item, "2026-12-02").freight == 40.0  # the old, wrong reading


def test_a_freight_estimate_with_no_stated_basis_is_unknown_not_a_total():
    item = CAT["AGG-20MM"]
    ln = QuoteLine("q", "S07", "metal", sku=item.sku, qty=5, qty_unit="brass", rate=1450.0,
                   rate_unit="tonne", gst_included=False, freight="extra_actual",
                   freight_amount=200.0)
    notes = _charge_basis(ln, "भाडं वेगळं. अंदाजे 200 रुपये.", item)
    assert "freight_amount_basis_unclear" in notes and ln.freight_amount is None
    assert not landed_cost(ln, BUYER, item, "2026-12-02").complete  # asked, not guessed


def test_a_total_freight_is_still_a_total():
    item = CAT["AGG-20MM"]
    ln = QuoteLine("q", "S07", "metal", sku=item.sku, qty=5, qty_unit="brass", rate=1450.0,
                   rate_unit="tonne", gst_included=False, freight="extra_fixed",
                   freight_amount=1000.0)
    notes = _charge_basis(ln, "freight Rs 1,000 for 5 brass, GST extra", item)
    assert not notes and "_freight_per" not in ln.spans
    assert landed_cost(ln, BUYER, item, "2026-12-02").freight == 200.0  # 1,000 over 5 brass


def test_the_engine_prices_the_brass_freight_per_tonne_end_to_end():
    world, req = _world("AGG-20MM", 4, "brass", ("S05", "S07"))
    svc = Services(world, TemplateDrafter())
    st = State("r", "s", "2026-12-02", req)
    st, _, _ = start(st, svc)
    ln = QuoteLine("q7", "S07", "metal", sku=req.sku, qty=4, qty_unit="brass", rate=1450.0,
                   rate_unit="tonne", gst_included=False, freight="extra_actual",
                   freight_amount=200.0)
    text = "वीस एमएम मेटल 1450 रुपये टन. जीएसटी वेगळा. भाडं अंदाजे 200 रुपये प्रति टन."
    st, _d, _ = _reply(st, svc, "S07", text, ln)
    th = st.threads["r-S07"]
    assert th.quote.spans["_freight_per"] == {"unit": "tonne"}
    assert th.landed is not None and th.landed.freight == 840.0
    assert isinstance(Limits, type)
