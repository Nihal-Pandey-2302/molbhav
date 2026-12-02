import json

from molbhav.contracts import Claim, OutboundMessage, QuoteLine
from molbhav.ledger import landed_cost
from molbhav.negotiate.claims import check
from molbhav.negotiate.draft import TemplateDrafter
from molbhav.negotiate.run import run_scenario
from molbhav.negotiate.state import Offer, State, Thread
from molbhav.negotiate.stubs import StubIntake, StubMatcher, stub_world


def _state():
    world, req, _ = stub_world()
    st = State("r", "s", "2026-12-02", req)
    item = world.catalogue[req.sku]

    def th(sid, rate):
        q = QuoteLine(f"q-{sid}", sid, "x", sku=req.sku, qty=2, qty_unit="tonne", rate=rate,
                      rate_unit="tonne", gst_included=False, freight="included")
        t = Thread(f"r-{sid}", sid, quote=q, landed=landed_cost(q, world.buyer, item, st.today),
                   quote_text=f"TMT 12mm {rate:.0f} per tonne, GST extra, delivery free")
        st.threads[t.thread_id] = t
        return t

    a, b = th("s1", 60000), th("s2", 58000)  # landed 70,800 and 68,440
    a.offer = Offer(57000.0, "tonne", 67260.0, 1)
    return world, st, a, b


def msg(text, claims, th):
    return OutboundMessage("o", th.thread_id, th.supplier_id, "en", text, "counter",
                           claims=[c.__dict__ for c in claims])


def test_honest_counter_passes():
    """A competitor is cited by the rate they wrote, with its stated basis, never a derived figure."""
    w, st, a, b = _state()
    basis = "Rs 58,000.00 per tonne, plus GST, freight included"
    cs = [Claim("Rs 57,000 per tonne", "own_offer", 57000.0, "limit:TMT-12-FE500D"),
          Claim(basis, "competing_price", 58000.0, b.quote.quote_line_id)]
    r = check(msg(f"We can do Rs 57,000 per tonne. Another supplier has quoted {basis}.", cs, a),
              a, st, w)
    assert r.ok, r.failures


def test_a_derived_landed_figure_for_a_competitor_is_blocked():
    """g3-full: 'competing price 420.11 matches no offer': a figure the agent computed."""
    w, st, a, b = _state()  # their rate is 58,000; 68,440 is our derived landed
    cs = [Claim("Rs 68,440 per tonne landed", "competing_price", 68440.0, b.quote.quote_line_id)]
    r = check(msg("Another quote is Rs 68,440 per tonne landed.", cs, a), a, st, w)
    assert not r.ok and "not the rate that supplier quoted" in r.failures[0]


def test_a_rate_that_is_not_in_the_competitors_own_message_is_blocked():
    w, st, a, b = _state()
    b.quote_text = "TMT 12mm, call for the rate"  # the number is not verbatim in their message
    cs = [Claim("Rs 58,000.00 per tonne", "competing_price", 58000.0, b.quote.quote_line_id)]
    r = check(msg("Another supplier has quoted Rs 58,000.00 per tonne.", cs, a), a, st, w)
    assert not r.ok and "verbatim" in r.failures[0]


def test_invented_competitor_is_blocked():
    w, st, a, _ = _state()
    cs = [Claim("Rs 50,000", "competing_price", 50000.0, "q-nope")]
    assert not check(msg("Someone quoted Rs 50,000.", cs, a), a, st, w).ok


def test_own_offer_must_match_record_and_stay_in_limits():
    w, st, a, _ = _state()
    bad = [Claim("Rs 50,000", "own_offer", 50000.0, "limit:TMT-12-FE500D")]
    assert not check(msg("We offer Rs 50,000.", bad, a), a, st, w).ok
    a.offer = Offer(70000.0, "tonne", 99999.0, 1)  # lands above walk-away 72,000
    over = [Claim("Rs 70,000", "own_offer", 70000.0, "limit:TMT-12-FE500D")]
    assert not check(msg("We offer Rs 70,000.", over, a), a, st, w).ok


def test_number_in_text_without_a_claim_is_blocked():
    w, st, a, _ = _state()
    cs = [Claim("Rs 57,000 per tonne", "own_offer", 57000.0, "limit:TMT-12-FE500D")]
    r = check(msg("We offer Rs 57,000 per tonne, and 40 buyers wait.", cs, a), a, st, w)
    assert not r.ok and "40" in r.failures[0]


def test_unclaimed_competitor_mention_is_blocked():
    w, st, a, _ = _state()
    assert not check(msg("Another supplier is cheaper.", [], a), a, st, w).ok


class LyingDrafter(TemplateDrafter):
    """Lies about a competing quote on the first draft, then behaves (or never behaves)."""

    def __init__(self, always):
        self.always, self.calls = always, 0

    def draft(self, purpose, lang, facts):
        self.calls += 1
        t, cs = super().draft(purpose, lang, facts)
        if purpose == "counter" and (self.always or self.calls < 6):
            cs.append(Claim("Rs 40,000 landed", "competing_price", 40000.0, "q-fake"))
            t += " Another quote is Rs 40,000 landed."
        return t, cs


def _run(tmp_path, drafter):
    world, req, sims = stub_world()
    reg = {}
    for s in sims.values():
        s.registry = reg
    out = tmp_path / "o"
    return run_scenario("stub", world, req, sims, StubIntake(reg), StubMatcher(), drafter, out,
                        "rl"), out


def test_lying_drafter_never_reaches_a_supplier(tmp_path):
    r, out = _run(tmp_path, LyingDrafter(always=True))
    sent = [json.loads(x) for x in (out / "transcript.jsonl").read_text().splitlines()]
    assert not any("40,000" in m.get("text", "") for m in sent)
    assert r.unsupported_claims == 0 and r.holds >= 1  # handed to owner after 3 failed drafts
    assert "claim_check_blocked" in (out / "audit.jsonl").read_text()


def test_redraft_recovers(tmp_path):
    _r, out = _run(tmp_path, LyingDrafter(always=False))
    sent = [json.loads(x) for x in (out / "transcript.jsonl").read_text().splitlines()]
    assert not any("40,000" in m.get("text", "") for m in sent)
    assert any(m.get("purpose") == "counter" for m in sent)


def test_string_claim_values_are_parsed_not_crashed():
    w, st, a, _ = _state()
    ok = [Claim("2 tonne", "quantity", "2 tonne")]
    assert check(msg("Hamein 2 tonne chahiye.", ok, a), a, st, w).ok
    bad = [Claim("5 tonne", "quantity", "5 tonne")]
    assert not check(msg("Hamein 5 tonne chahiye.", bad, a), a, st, w).ok
    junk = [Claim("x", "own_offer", "lots", "limit:TMT-12-FE500D")]
    assert not check(msg("x", junk, a), a, st, w).ok  # no number: blocked, not a crash


def test_pack_size_in_the_item_name_is_not_an_order_quantity():
    w, st, a, _ = _state()
    w.catalogue[st.requirement.sku].name = "Cement PPC 50 kg bag"
    pack = [Claim("50 kg", "quantity", "50 kg")]
    assert check(msg("Hamein Cement PPC 50 kg bag chahiye.", pack, a), a, st, w).ok
    wrong = [Claim("5 tonne", "quantity", "5 tonne")]
    assert not check(msg("Hamein 5 tonne chahiye.", wrong, a), a, st, w).ok
