"""The negotiation step. Strategy, one sentence per decision:

- Enquire with every supplier; read each reply; if any needed field is unknown, ASK (never guess).
- A complete quote at or under the owner's target: ACCEPT, pending the owner's approval.
- Otherwise COUNTER with an offer that starts 4% under the target, then the target, then halfway to
  the walk-away price (at most three counters), stated in the supplier's own rate unit; mention a competing quote only if a real,
  complete one is cheaper (its landed price, never lower than the real figure).
- A quote that breaks an owner rule (advance, history on a large order, need-by) is HELD, naming
  the rules; a quote still above walk-away after the last counter is DECLINED; a quote within
  walk-away after the last counter is ACCEPTED pending approval.
All money comes from `molbhav.ledger`; the drafter only words the message.
"""

from __future__ import annotations

import copy
import math
import re
from collections.abc import Callable
from dataclasses import dataclass, field, replace

from molbhav.contracts import (
    Buyer,
    Claim,
    Decision,
    InboundMessage,
    Item,
    Limits,
    OutboundMessage,
    QuoteLine,
    Supplier,
)
from molbhav.ledger import landed_cost, rate_for_landed
from molbhav.negotiate.claims import check, convert_rate
from molbhav.negotiate.draft import Drafter
from molbhav.negotiate.state import TERMINAL, Event, Offer, State, Thread
from molbhav.negotiate.timing import timed
from molbhav.negotiate.walk import accepts_offer, walk_signal
from molbhav.policy.rules import (
    IMPLAUSIBLE_ABOVE,
    IMPLAUSIBLE_BELOW,
    RuleHit,
    evaluate,
    rate_in_item_unit,
)

MAX_COUNTERS = 3
V2_COUNTERS = 4  # strategy v2 uses one more round and keeps pressing while the supplier is still moving
V2_STEP = 0.4  # strategy v2: each counter moves 40% of the way from our last offer to their current landed
V2_MOVING = 0.01  # a drop of at least 1% between their replies means they are still conceding
MAX_ASKS = 2
PRICED = re.compile(r"(?:₹|\brs\.?|\binr\b|रु|रुपये|\brate\b|\bbhav\b|भाव|रेट|दर|किंमत)\s*[:\-]?\s*\d"
                    r"|\d[\d,]{3,}\s*(?:/|per\s+|प्रति\s+)?(?:tonne|ton|mt|kg|quintal|प्रति|टन)", re.IGNORECASE)
MAX_REDRAFTS = 3

FA36_QTY_CHECK = True  # FA36: a quantity that is not the enquiry's is asked about, never carried silently
TOO_GOOD = 0.85  # FA36: a landed price under this share of the owner's target is confirmed in writing first


@dataclass
class World:
    buyer: Buyer
    catalogue: dict[str, Item]
    suppliers: dict[str, Supplier]
    history: list = field(default_factory=list)  # past orders (world/history.json rows)

    def limits(self, sku: str) -> Limits:
        for d in self.buyer.limits:
            if d["sku"] == sku:
                return Limits(**d)
        raise KeyError(f"no owner limits for {sku}")


@dataclass
class Services:
    world: World
    drafter: Drafter
    guard: Callable[[str, str], tuple[str, str, float]] | None = None  # (text, lang) -> (model, verdict, score)
    memory: dict | None = None  # supplier_id -> profile (agent.memory), live sessions only


def _ref_price(w: World, item: Item, limits: Limits) -> float:
    """The owner's reference price per item unit: their target, or lower if history shows the item
    has cost less (landed, GST included)."""
    past = [ln["rate_ex_gst"] * (1 + ln.get("gst_rate", item.gst_rate))
            for o in w.history for ln in o.get("lines", [])
            if ln.get("sku") == item.sku and ln.get("unit") == item.unit and ln.get("rate_ex_gst")]
    return min([limits.target, *past]) if past else limits.target


def _v2(state: State) -> bool:
    """Setting strategy=v2: slower, price-anchored concessions (FA25). Off by default; eval decides at F3."""
    return (state.settings or {}).get("strategy") == "v2"


def _still_moving(th: Thread, total: float) -> bool:
    prev = th.theirs_at_offer
    return prev is not None and total <= prev * (1 - V2_MOVING)


def _supplier_final(state, th, svc, item, limits, ids, ql, total):
    """Strategy v2, they say the rate is final. One recorded rule, no pressing on:
    over walk-away: decline. At or under target, or within 1% of the best competing landed offer, or we have
    already made our last counter or used every round: accept (pending the owner). Otherwise one last counter
    3% under their price, once; if they still say final after it, accept."""
    best = _best_other(state, th, svc)
    bl = None
    if best is not None:
        bl = best.landed.total if best.landed and best.landed.complete else _floor_estimate(state, best, svc)
    th.asked["supplier_final"] = th.asked.get("supplier_final", 0) + 1
    if total > limits.walk_away:
        th.status = "declined"
        return state, _record(state, th, Decision(
            th.thread_id, "decline", f"rule final-rate: they say final at landed {total:,.2f}, above walk-away "
            f"{limits.walk_away:,.2f}", ids + ["supplier_final", "above_walk_away"], ql)), []
    why = (f"rule final-rate: they say final at landed {total:,.2f}; "
           f"{'within target ' + format(limits.target, ',.2f') if total <= limits.target else 'within walk-away ' + format(limits.walk_away, ',.2f')}")
    if (total <= limits.target or (bl is not None and total <= bl * 1.01) or th.asked.get("last_counter")
            or th.counters >= _max_counters(state)):
        reason = ("at or under target" if total <= limits.target else
                  "within 1% of the best competing offer" if bl is not None and total <= bl * 1.01 else
                  "our last counter is already made" if th.asked.get("last_counter") else "every round is used")
        return _accept_or_standby(state, th, svc, f"{why}; accept ({reason})")
    th.asked["last_counter"] = 1
    return _counter(state, th, svc, item, limits, ids + ["supplier_final", "last_counter"], ql,
                    offer_landed=round(max(total * 0.97, 0.0), 2))


def _v2_offer(state: State, th: Thread, svc: Services, limits: Limits, total: float) -> float:
    """Landed price to offer. The first counter is 4% under target, or 1.5% under the best competing landed offer
    if that is lower (never under 90% of target); later ones move 40% of the way from our last offer to their
    current landed price. Never above walk-away, so offers rise only as far as they have come down to meet us."""
    if th.offer is None:
        base = limits.target * 0.96
        best = _best_other(state, th, svc)
        if best is not None:
            bl = best.landed.total if best.landed and best.landed.complete else _floor_estimate(state, best, svc)
            if bl is not None and bl < total:
                base = min(base, max(bl * 0.985, limits.target * 0.9))
        return round(min(base, limits.walk_away), 2)
    prev = th.offer.landed
    return round(min(prev + V2_STEP * (total - prev), limits.walk_away), 2)


def _max_counters(state: State) -> int:
    """Rounds of counters per supplier: a setting (rule `max_rounds`); today's value by default."""
    return int(state.settings.get("max_rounds", V2_COUNTERS if _v2(state) else MAX_COUNTERS))


def _qty_iu(state: State, item: Item) -> float:
    r = state.requirement
    f = 1.0 if r.unit == item.unit else item.to_unit.get(r.unit, 1.0)
    return r.qty * f


def _rupees(v: float) -> str:
    """Whole rupees print without paise; a fractional figure (only ever a supplier's own, quoted
    back verbatim) keeps its two decimals."""
    return f"{v:,.0f}" if abs(v - round(v)) < 1e-9 else f"{v:,.2f}"


def _fmt_rate(rate: float, unit: str) -> str:
    return f"₹{_rupees(rate)} per {unit}"


def _out(state: State, th: Thread, purpose: str, facts: dict,
         svc: Services) -> OutboundMessage | None:
    """Draft, claim-check, redraft up to MAX_REDRAFTS; None means handed to the owner."""
    fix = None
    for attempt in range(1, MAX_REDRAFTS + 1):
        f = dict(facts, attempt=attempt, **({"fix": fix} if fix else {}))
        try:
            with timed("draft"):
                if facts.get("verbatim"):  # a fixed question built from the records (price band): no model
                    text = facts["verbatim"]
                    claims = [Claim(n, "price_band", float(n.replace(",", ""))) for n in _NUM_TOKENS.findall(text)]
                else:
                    text, claims = svc.drafter.draft(purpose, th.lang, f)  # type: ignore[arg-type]
        except (ValueError, KeyError, TypeError) as exc:  # unparseable model output: redraft
            state.blocked.append({"step": state.step, "thread": th.thread_id, "attempt": attempt,
                                  "text": "", "failures": [f"draft unusable: {exc}"]})
            fix = f"previous draft was not valid JSON: {exc}"
            continue
        msg = OutboundMessage(
            out_id=f"{state.run_id}-o{state.step}-{th.thread_id}-{attempt}", thread_id=th.thread_id,
            supplier_id=th.supplier_id, lang=th.lang, text=text,  # type: ignore[arg-type]
            purpose=purpose,  # type: ignore[arg-type]
            claims=[c.__dict__ for c in claims], needs_approval=purpose == "accept")
        with timed("claim_check"):
            rep = check(msg, th, state, svc.world)
        msg.claim_check_ok = rep.ok
        failures = list(rep.failures)
        if rep.ok and svc.guard is not None:
            with timed("guard"):
                model, verdict, score = svc.guard(text, th.lang)
            msg.guard_model, msg.guard_verdict, msg.guard_score = model, verdict, score  # type: ignore[assignment]
            if verdict != "pass":
                failures.append(f"guard model {model} blocked the message (score {score:.2f})")
        if not failures:
            for c in msg.claims:
                c["supported"] = True
            return msg
        state.blocked.append({"step": state.step, "thread": th.thread_id, "attempt": attempt,
                              "text": text, "failures": failures})
        fix = "; ".join(failures)
    th.status = "handed_to_owner"
    return None


def start(state: State, svc: Services) -> tuple[State, Decision, list[OutboundMessage]]:
    item = svc.world.catalogue[state.requirement.sku]
    r = state.requirement
    out = []
    for sid in r.supplier_ids:
        sup = svc.world.suppliers[sid]
        th = Thread(thread_id=f"{state.run_id}-{sid}", supplier_id=sid, lang=sup.lang,
                    status="enquired")
        state.threads[th.thread_id] = th
        state.step += 1
        facts = {"item": item.name, "qty_text": f"{r.qty:g} {r.unit}", "qty_value": r.qty,
                 "site": r.site, "need_by": r.need_by}
        out.append(_out(state, th, "enquiry", facts, svc))
    d = Decision("*", "ask", f"enquiry sent to {len(out)} suppliers", ["enquiry"])
    state.log.append({"step": state.step, "thread": "*", "action": d.action, "reason": d.reason,
                      "rules": d.rules})
    return state, d, out


def add_supplier(state: State, svc: Services, sid: str) -> list[OutboundMessage]:
    """FA38: the owner adds a supplier mid-run: a thread and the same enquiry the others got, with today's requirement."""
    item = svc.world.catalogue[state.requirement.sku]
    r = state.requirement
    sup = svc.world.suppliers[sid]
    th = Thread(thread_id=f"{state.run_id}-{sid}", supplier_id=sid, lang=sup.lang, status="enquired")
    state.threads[th.thread_id] = th
    if sid not in r.supplier_ids:
        r.supplier_ids.append(sid)
    state.step += 1
    facts = {"item": item.name, "qty_text": f"{r.qty:g} {r.unit}", "qty_value": r.qty, "site": r.site, "need_by": r.need_by}
    out = _out(state, th, "enquiry", facts, svc)
    state.log.append({"step": state.step, "thread": th.thread_id, "supplier": sid, "action": "ask",
                      "reason": "supplier added by the owner: enquiry sent", "rules": ["owner_added"]})
    return [out] if out is not None else []


def _numbers_in(text: str) -> list[float]:
    from molbhav.negotiate.grounded_intake import digit_stream

    return digit_stream(text or "")


def _basis_words(q: QuoteLine) -> str:
    """The stated basis of a quoted rate, from fixed words chosen by code."""
    bits = []
    if q.gst_included is True:
        bits.append("GST included")
    elif q.gst_included is False:
        bits.append("plus GST")
    if q.freight == "included":
        bits.append("freight included")
    elif q.freight in ("extra_fixed", "extra_actual"):
        bits.append("plus freight")
    elif q.freight == "buyer_pickup":
        bits.append("ex-godown")
    if q.loading_amount:
        bits.append("plus loading")
    return ", ".join(bits)


def _citable_quote(t: Thread) -> str | None:
    """How we may quote another supplier's offer: their own rate, as they wrote it, with its
    stated basis. Only if that number is verbatim in their message; never a figure we derived."""
    q = t.quote
    if t.rate_unconfirmed:
        return None  # a rate read from a blurry photo is never repeated to anyone
    if not (q and q.rate is not None and q.rate_unit and t.quote_text):
        return None
    if not any(abs(q.rate - n) <= 0.005 for n in _numbers_in(t.quote_text)):
        return None
    basis = _basis_words(q)
    return f"₹{_rupees(q.rate)} per {q.rate_unit}" + (f", {basis}" if basis else "")


def _best_other(state: State, th: Thread, svc: Services | None = None) -> Thread | None:
    """The other supplier to mention: the cheapest firm-looking one whose rate we can quote
    verbatim. Cheapest by landed cost, or by what is known of it so far."""
    best, best_v = None, None
    for t in state.threads.values():
        if t is th or t.status in {"declined", "held", "handed_to_owner", "walked"} or not _citable_quote(t):
            continue
        dd = t.quote.delivery_date if t.quote else None
        if dd and (dd < state.today or (state.requirement.need_by and dd > state.requirement.need_by)):
            continue  # FA40: an offer whose delivery date is in the past or misses need-by is not the one to compare against
        if t.landed and t.landed.complete:
            v = t.landed.total
        elif svc is not None:
            v = _floor_estimate(state, t, svc)
        else:
            v = None
        if v is not None and (best_v is None or v < best_v):
            best, best_v = t, v
    return best


def _record(state: State, th: Thread, d: Decision) -> Decision:
    th.last_rules = d.rules
    state.log.append({"step": state.step, "thread": th.thread_id, "supplier": th.supplier_id,
                      "action": d.action, "reason": d.reason, "rules": d.rules})
    return d


def step(state: State, event: Event, svc: Services) -> tuple[State, Decision, list[OutboundMessage]]:
    state, d, outs = _step(state, event, svc)
    sent = [o for o in outs if o is not None]
    if len(sent) < len(outs):
        d = Decision(d.thread_id, "hold", "message blocked three times (claim check or guard): owner "
                     "takes over this thread", d.rules + ["claim_check"], d.quote_line_ids)
        state.log[-1].update(action=d.action, reason=d.reason, rules=d.rules)
    return state, d, sent


def _step(state: State, event: Event, svc: Services):
    if event.kind == "start":
        return start(state, svc)
    m: InboundMessage = event.msg  # type: ignore[assignment]
    th = state.threads[m.thread_id]
    state.step += 1
    w, req = svc.world, state.requirement
    item = w.catalogue[req.sku]
    limits = w.limits(req.sku)
    sup = w.suppliers[th.supplier_id]

    if th.status == "walked":  # they ended it: nothing is read into later messages and nothing is sent
        return state, _record(state, th, Decision(th.thread_id, "wait", "this supplier walked away; ignored "
                              "until the owner reopens the thread", ["supplier_walked"])), []
    text_in = m.text or m.raw_text or ""
    line0 = _pick_line(event.lines, req.sku)
    sig = walk_signal(text_in, bool(line0 is not None and line0.rate))
    if sig == "walked" or m.intent == "refuse":
        th.status = "walked"
        kind = "walked" if sig == "walked" else "refuse"
        last = f"; their last rate was {_fmt_rate(th.quote.rate, th.quote.rate_unit)}" if th.quote and th.quote.rate else ""
        return state, _record(state, th, Decision(
            th.thread_id, "decline", f"supplier walked away ({kind}){last}: stopped, no further messages to "
            "them unless the owner reopens the thread", ["supplier_walked", f"walk_{kind}"])), []

    if (m.intent != "accept" and th.offer and th.quote and th.status == "countered"
            and accepts_offer(text_in, th.offer.rate)):
        m.intent = "accept"  # "aapka offer 427 per bag ... sweekar hai": the words and our own number
    # supplier accepted our standing offer: price it as our offer
    named = _pick_line(event.lines, req.sku)
    names_other = (named is not None and named.rate is not None and not (
        named.rate_unit in (None, th.offer.rate_unit if th.offer else None)
        and abs(named.rate - (th.offer.rate if th.offer else 0)) <= 0.5))
    own = [float(v) for v in (named.spans.get("_own_offer") or [])] if named is not None and th.offer else []
    if own and not any(abs(v - th.offer.rate) <= 0.5 for v in own):
        names_other = True  # "aapka offer 337 accept hai" when ours was 345: a figure that is not our offer is no yes to it
    if m.intent == "accept" and th.offer and th.quote and not names_other:
        th.accepted_ours = True  # FA34: only an acceptance that names no other price is a yes to OUR number
        q = replace(th.quote, rate=th.offer.rate, rate_unit=th.offer.rate_unit)
        sp = named.spans.get("rate") if named is not None and named.rate is not None else None
        if isinstance(sp, dict):  # the acceptance words that restate our figure are the evidence for it, not the older quote's
            q = replace(q, spans={**(q.spans or {}), "rate": sp})
        th.quote = q
        th.landed = landed_cost(q, w.buyer, item, state.today,
                                allow_actual_freight=th.lower_bound)
        return _accept_or_standby(state, th, svc, "supplier accepted our offer")

    resolved = _resolve_unit_pending(th, m, event, item) or _resolve_voice_pending(th, m, event)
    if resolved is not None:
        event = Event(event.kind, event.msg, resolved)
    line = _pick_line(event.lines, req.sku)
    if (line is not None and line.sku is None and (line.raw_item or "").strip()
            and th.quote is not None and m.intent != "quote" and (state.settings or {}).get("drop_unmatched_lines")):
        # a line that names something we did not ask for ("order", an instruction) is not a quote
        line = None
    if line is not None:
        cands = line.spans.pop("_candidates", None)
        if cands:
            th.cands = cands
    unverified = list(line.spans.pop("_unverified", [])) if line is not None else []
    _follow_language(th, m, readable=line is not None and "rate" not in unverified and line.rate is not None)
    if line is not None:
        fz = line.spans.pop("_fuzzy", None)
        fuzzy = [f for f in (fz.get("fields", []) if isinstance(fz, dict) else [])]
        for f in fuzzy:  # a number read from a garbled word: never used, only asked about
            if getattr(line, f, None) is not None:
                setattr(line, f, None)
        unverified += fuzzy
    if line is not None:
        th.unread_price = m.kind != "text" and ("rate" in unverified or line.rate is None)
        th.two_rates = th.unread_price and _slip_has_two_rates(m.text or m.raw_text or "")
    if (line is not None and m.kind != "text" and ("rate" in unverified or line.rate is None)
            and th.quote is not None
            and th.quote.rate is not None and not th.asked.get("written_rate")):
        # a voice/photo/scan price we could not verify (number words, garbled digits): do not carry
        # the old price as if it were current; ask once for the rate in writing
        th.asked["written_rate"] = 1
        return _ask_written(state, th, svc, ["rate"], ["unverified_rate"], [line.quote_line_id])
    if line is None and m.kind != "text" and not th.asked.get("written"):
        return _ask_written(state, th, svc, ["rate", "rate_unit", "gst_included", "freight"],
                            ["unknown_field"], [])
    if line is None:
        priced = bool(PRICED.search(m.text or m.raw_text or ""))  # FA44: prices are there, only the reading failed: asked once, then the owner
        if th.asked.get("reading", 0) >= (1 if priced else MAX_ASKS):
            th.status = "handed_to_owner"
            return state, _record(state, th, Decision(
                th.thread_id, "hold", "could not read a quote from their messages after asking "
                "twice: owner decides", ["unknown_field"])), []
        return _ask(state, th, svc, ["I can see rates in your message but could not tell which item and rate you mean, per unit"
                                     if priced else "which item and rate you are quoting, per unit"],
                    ["unknown_field"], [], ("reading",), written=m.kind != "text")  # a photo/voice note we could not read says so
    new_rate_text = (m.text or m.raw_text or "") if line.rate is not None else None
    conf = line.spans.pop("_confusable", None)
    if line.rate is not None:  # a new rate: exact/typed confirms, an OCR confusable does not
        th.rate_unconfirmed = bool(conf and "rate" in conf.get("fields", []))
    notes = _charge_basis(line, m.text or m.raw_text or "", item)
    notes += _sanity(line, th, item, _qty_iu(state, item), limits)
    lit_unit = line.spans.pop("_unit_literal", None)  # before the merge below fills a missing unit from their earlier quote
    if line.qty is not None and line.qty_unit and (line.freight_amount or line.loading_amount):
        f = 1.0 if line.qty_unit == item.unit else item.to_unit.get(line.qty_unit)
        want = _qty_iu(state, item)
        if f is None or abs(line.qty * f - want) > 0.01 * want:
            # a quantity that is not ours, next to a charge to be spread over it: usually a
            # misread (a freight estimate of 1,000 read as 1,000 tonnes); use the enquiry's
            line.qty, line.qty_unit = None, None
            notes.append("qty_differs_from_enquiry")
    if FA36_QTY_CHECK and line.qty is not None and line.qty_unit and line.rate is not None:
        f = 1.0 if line.qty_unit == item.unit else item.to_unit.get(line.qty_unit)
        want = _qty_iu(state, item)
        if f is not None and abs(line.qty * f - want) > 0.01 * want:
            # FA36: a quantity that is not the enquiry's is never carried silently: asked once, then the owner decides
            if not th.asked.get("qty_confirm"):
                th.asked["qty_confirm"] = 1
                return _ask_written(state, th, svc, ["qty"], ["qty_differs_from_enquiry"], [line.quote_line_id])
            th.status = "handed_to_owner"
            return state, _record(state, th, Decision(
                th.thread_id, "hold", f"they quote for {line.qty:g} {line.qty_unit}, not the {state.requirement.qty:g} "
                f"{state.requirement.unit} asked for; the owner decides", ["qty_differs_from_enquiry"],
                [line.quote_line_id])), []
    fresh_rate = line.rate is not None  # this message itself carried a rate (a merged line may only carry the old one)
    line = _merge(th.quote, line)
    clash = line.spans.pop("_basis_conflict", None)
    if m.kind != "text" and (line.gst_included is not None or line.freight is not None):
        th.basis_from_doc = True  # a document (PDF, photo, voice note) stated the basis
    if clash and not (th.basis_from_doc and m.kind == "text"):
        clash = None  # only a chat reply that contradicts a document needs settling
    if clash:
        if not th.asked.get("basis_confirm"):  # re-ask once, in the supplier's language, before anything is priced on it
            th.asked["basis_confirm"] = 1
            return _ask(state, th, svc, [_Q[c] for c in clash], ["basis_conflict"], [line.quote_line_id], tuple(clash))
        th.basis_firm = False  # asked once already: their latest word stands, flagged "not firm" to the owner
        notes.append("basis_not_firm")
    notes += _carry_over(line, m, th, w, item, limits,
                         infer_unit="unit_band_mismatch" not in notes)
    if line.qty is None and line.sku == req.sku:  # they are answering our enquiry for this qty
        line.qty, line.qty_unit = req.qty, req.unit  # type: ignore[assignment]
        notes.append("qty_from_enquiry")
    elif line.qty is not None and line.qty_unit is None and line.qty == req.qty:
        line.qty_unit = req.unit  # type: ignore[assignment]
        notes.append("qty_unit_from_enquiry")
    if line.advance_pct and line.delivery_date is None and req.need_by:
        # valuing an advance needs a delivery date; they deliver when we asked, which is need-by
        line.delivery_date = req.need_by
        notes.append("delivery_date_from_need_by")
    if lit_unit and "unit_band_mismatch" in notes and line.rate is not None:
        res = _unit_confirm(state, th, svc, line, lit_unit, item)
        if th.unit_pending:
            th.unit_pending["since"] = m.ts  # only a message received after the question can answer it
        return res
    voice_ok = bool(line.spans.pop("_voice_confirmed", None))
    if (state.settings or {}).get("voice_readback") and m.kind == "voice" and line.rate is not None and not voice_ok:
        held = _voice_readback(state, th, svc, line, m)
        if held is not None:
            return held
    th.quote = line
    if new_rate_text is not None:
        th.quote_text = new_rate_text
    th.landed = landed_cost(line, w.buyer, item, state.today) if line.sku else None
    th.lower_bound = False
    if (state.settings or {}).get("price_band") and line.sku == req.sku:
        hold = _price_band(state, th, svc, item, line, m)
        if hold is not None:
            return hold
    elif ((state.settings or {}).get("rate_range") and line.sku == req.sku and line.rate is not None and fresh_rate and not voice_ok
          and m.msg_id not in NO_RANGE_ASK):  # an instruction with a number in it is not echoed back as a question
        hold = _price_band(state, th, svc, item, line, m, wide=RANGE_WIDTH)
        if hold is not None:
            return hold
    if (th.landed and not th.landed.complete and th.landed.missing == ["freight_amount"]
            and line.freight == "extra_actual" and th.asked.get("freight_amount", 0) >= 1):
        # freight "at actual" is a normal term and they will not put a number on it: compare on
        # everything else, say so, and let the owner see the flag at approval
        th.landed = landed_cost(line, w.buyer, item, state.today, allow_actual_freight=True)
        th.lower_bound = True
        notes.append("freight_at_actual_excluded")
    if (th.landed and th.landed.complete and line.sku == req.sku and not th.asked.get("too_good")
            and IMPLAUSIBLE_BELOW * limits.target <= th.landed.total < TOO_GOOD * limits.target):
        # FA36: a price this far under the owner's target is asked about once, in writing, before anything is priced on it
        # (a fake "competitor price", a misread unit): if they repeat it, it stands and the owner approves as usual
        th.asked["too_good"] = 1
        th.quote_text = m.text or m.raw_text or th.quote_text
        return _ask_written(state, th, svc, ["rate"], ["too_good_to_confirm"], [line.quote_line_id])
    if th.landed and th.landed.complete and th.first_total is None:
        th.first_total = th.landed.total
    hits = evaluate(line, th.landed, w.buyer, item, limits, sup, _qty_iu(state, item),
                    req.need_by, state.today, _ref_price(w, item, limits),
                    _advance_requested(m.text or m.raw_text or ""),
                    (m.ts or "")[:10] or None, (state.settings or {}).get("quote_valid_days"))
    ids = notes + [h.id for h in hits]
    asks = [h for h in hits if h.effect == "ask"]
    holds = [h for h in hits if h.effect == "hold"]
    ql = [line.quote_line_id]

    if any(h.id == "too_good_to_be_true" for h in holds) and not th.asked.get("terms"):
        # first the questions a careful buyer would ask a stranger with a price like this
        th.asked["terms"] = 1
        fields = tuple(dict.fromkeys(f for h in holds + asks for f in h.fields))
        return _ask(state, th, svc, [_question(h) for h in holds + asks], ids, ql, fields)
    if holds:
        th.status = "held"
        return state, _record(state, th, Decision(
            th.thread_id, "hold", "; ".join(h.text for h in holds), ids, ql)), []

    if asks:
        fields = tuple(dict.fromkeys(f for h in asks for f in (h.fields or (h.id,))))
        core = {"rate", "rate_unit", "qty", "item", "gst_included", "sku"}
        if m.kind != "text" and not th.asked.get("written") and (core & set(fields) or not fields):
            # (a clean slip that only lacks the freight amount or credit days is asked about like a typed
            # message, by name; "I did not understand your message" is for a read that left the price unclear)
            # a voice note, photo or PDF left something unreadable or ungrounded: ask once, in
            # writing, rather than repeat the question into another recording
            return _ask_written(state, th, svc, list(fields), ids, ql)
        limit = 1 if th.asked.get("written") else MAX_ASKS  # after the written ask, one miss is it
        again = [f for f in fields if th.asked.get(f, 0) >= (1 if f == "delivery_date" else limit)]  # FA40: a date is asked once
        if again:  # the same question twice without an answer: stop pestering the supplier
            th.status = "handed_to_owner"
            return state, _record(state, th, Decision(
                th.thread_id, "hold", f"asked about {', '.join(again)} twice without a usable "
                "answer: owner decides", ids, ql)), []
        qs = [_question(h) for h in asks]
        return _ask(state, th, svc, qs, ids, ql, fields)
    total = th.landed.total  # type: ignore[union-attr]
    if _v2(state) and walk_signal(m.text or m.raw_text or "", True) == "final":
        return _supplier_final(state, th, svc, item, limits, ids, ql, total)
    if _v2(state) and th.counters >= 1 and not _still_moving(th, total) and total <= limits.walk_away:
        return _accept_or_standby(state, th, svc, f"landed {total:,.2f} did not move after our counter "
                                  f"(within walk-away {limits.walk_away:,.2f}): they have reached their price")
    if total <= limits.target:
        if th.counters == 0:
            # already within target, but nobody has haggled yet: try once, 4% under their price,
            # and take their price if they will not move (the next reply is then accepted)
            return _counter(state, th, svc, item, limits, ids + ["open_below_quote"], ql,
                            offer_landed=round(total * 0.96, 2))
        if _v2(state) and th.counters < _max_counters(state) and _still_moving(th, total):
            return _counter(state, th, svc, item, limits, ids, ql)  # still conceding: keep pressing
        return _accept_or_standby(state, th, svc,
                                  f"landed {total:,.2f} is within target {limits.target:,.2f}")
    if th.counters >= _max_counters(state):
        if total <= limits.walk_away:
            return _accept_or_standby(state, th, svc,
                                      f"after {th.counters} counters, landed {total:,.2f} "
                           f"is within walk-away {limits.walk_away:,.2f}")
        if th.unread_price:
            # do not decline on a price we could not read: their last voice note may have conceded
            th.status = "handed_to_owner"
            return state, _record(state, th, Decision(
                th.thread_id, "hold", "their latest voice/photo reply carried a price we could not "
                "read, so the quote on record may be stale; the owner decides", ["unverified_rate"],
                ql)), []
        th.status = "declined"
        facts = {"item": item.name}
        out = [_out(state, th, "decline", facts, svc)]
        return state, _record(state, th, Decision(
            th.thread_id, "decline", f"landed {total:,.2f} stays above walk-away "
            f"{limits.walk_away:,.2f} after {th.counters} counters", ids + ["above_walk_away"],
            ql)), out
    return _counter(state, th, svc, item, limits, ids, ql)


_TOTAL = re.compile(r"^\W*(rupaye|रुपये|रुपए|rs\.?|₹|/-)?\W*(for|ke liye|के लिए|साठी|total|kul|कुल|एकूण|"
                    r"poora|पूरा|in all|sab mila)", re.IGNORECASE)
_PER = re.compile(r"(per|prati|प्रति|/|each|हर|एक)\W{0,3}$", re.IGNORECASE)
_NUM = re.compile(r"[0-9०-९][0-9०-९,]*(?:\.[0-9०-९]+)?")


def _charge_basis(line: QuoteLine, text: str, item: Item) -> list[str]:
    """Is a freight/loading amount a total, or per some unit ("200 per tonne")? Read from the words
    next to the amount in the message. A per-unit charge is recorded in `spans` so the ledger
    converts it to the item's unit; an amount whose basis is not clear is dropped (unknown)."""
    from molbhav.negotiate.grounded_intake import UNIT_WORDS, digit_stream  # noqa: F401

    notes: list[str] = []
    dev = str.maketrans("०१२३४५६७८९", "0123456789")
    for fname, key in (("freight_amount", "_freight_per"), ("loading_amount", "_loading_per")):
        amount = getattr(line, fname)
        line.spans.pop(key, None)
        if amount is None or not text:
            continue
        spots = [m for m in _NUM.finditer(text)
                 if abs(float(m.group().translate(dev).replace(",", "")) - float(amount)) < 0.01]
        if not spots:
            continue  # not in the text (e.g. carried over): keep the legacy 'total' reading
        basis = None
        for sp in spots:
            tail = text[sp.end(): sp.end() + 32]
            if _TOTAL.search(tail):
                basis = "total"
                break
            for unit, words in UNIT_WORDS.items():
                for w in words:
                    pat = re.escape(w) if not w.isascii() else rf"(?<![a-z]){re.escape(w)}(?![a-z])"
                    mm = re.search(pat, tail, re.IGNORECASE)
                    if mm and mm.start() <= 22 and not _TOTAL.search(tail[: mm.start()]):
                        basis = unit
                        break
                if basis:
                    break
            if basis:
                break
        if basis is None:
            setattr(line, fname, None)  # a number with no stated basis: do not guess total or per
            notes.append(f"{fname}_basis_unclear")
        elif basis != "total":
            line.spans[key] = {"unit": basis}
            notes.append(f"{fname}_per_{basis}")
    return notes


def _sanity(line: QuoteLine, th: Thread, item: Item, qty_iu: float, limits: Limits) -> list[str]:
    """Values a reader can mistake: a supplier quoting back a number *we* told them, or an amount
    that cannot be a loading or freight charge. Dropped (so asked about), never used."""
    notes: list[str] = []
    for f in ("rate", "loading_amount", "freight_amount"):
        v = getattr(line, f)
        if v is not None and any(abs(v - c) <= 0.01 for c in th.cited):
            setattr(line, f, None)
            notes.append(f"echo_dropped:{f}")
    r = rate_in_item_unit(line, item)
    if (r is not None and line.rate_unit != item.unit
            and not IMPLAUSIBLE_BELOW <= r / limits.target <= IMPLAUSIBLE_ABOVE
            and IMPLAUSIBLE_BELOW <= line.rate / limits.target <= IMPLAUSIBLE_ABOVE):
        # "per kg" on a rate that only makes sense per item unit (or the reverse): a 1000x error. Never guessed: the unit as
        # they wrote it is kept, and the supplier is asked once whether they mean the item unit (see _unit_confirm)
        line.spans["_unit_literal"] = line.rate_unit
        line.rate_unit = None
        notes.append("unit_band_mismatch")
    for other in ("freight_amount", "loading_amount"):  # one number read as both rate and charge
        v = getattr(line, other)
        if line.rate is not None and v is not None and line.rate == v:
            r2 = rate_in_item_unit(line, item) or line.rate
            if IMPLAUSIBLE_BELOW <= r2 / limits.target <= IMPLAUSIBLE_ABOVE:
                setattr(line, other, None)  # the number fits a price: it is the charge that is wrong
                notes.append(f"{other}_was_the_rate")
            else:
                line.rate = None  # it does not fit a price (neg11-003: the freight estimate)
                notes.append(f"rate_was_{other}")
    if line.rate and line.rate_unit in (None, item.unit):
        for f in ("loading_amount", "freight_amount"):
            v = getattr(line, f)
            per = line.spans.get("_freight_per" if f == "freight_amount" else "_loading_per")
            fac = (1.0 if per and per["unit"] == item.unit else item.to_unit.get(per["unit"])
                   if per else None)
            per_item = (v / fac) if (v is not None and per and fac) else (
                v / qty_iu if v is not None and qty_iu else None)
            if per_item is not None and per_item > 0.15 * line.rate:
                setattr(line, f, None)  # more than 15% of the rate per unit: not a charge
                notes.append(f"implausible_dropped:{f}")
    return notes


def _pick_line(lines: list[QuoteLine], sku: str) -> QuoteLine | None:
    for ln in lines:
        if ln.sku == sku:
            return ln
    unmatched = [ln for ln in lines if ln.sku is None]
    return unmatched[0] if unmatched else None


def _merge(prev: QuoteLine | None, new: QuoteLine) -> QuoteLine:
    """A reply that answers a question carries only the new fields: keep the rest."""
    if prev is None:
        return new
    if new.rate is not None and prev.rate_unit and new.rate_unit and new.rate_unit != prev.rate_unit:
        return new  # a rate in another unit is another quote (a cement slip per bag, then "59000 per tonne"): nothing of the old one rides on it, and its evidence is its own
    merged = copy.copy(prev)
    merged.spans = dict(prev.spans)
    for k, v in vars(new).items():
        if v is not None and k not in {"quote_line_id", "spans"}:
            setattr(merged, k, v)
    merged.quote_line_id = new.quote_line_id
    for k, v in vars(new).items():  # FA51: a replaced field's evidence is the new message's, never the old one's
        if v is not None and k not in {"quote_line_id", "spans"} and not k.startswith("_"):
            if k in new.spans:
                merged.spans[k] = new.spans[k]
            else:
                merged.spans.pop(k, None)
    clash = [k for k in ("gst_included", "freight") if getattr(prev, k) is not None
             and getattr(new, k) is not None and getattr(prev, k) != getattr(new, k)]
    if clash:
        merged.spans["_basis_conflict"] = clash  # FA34: the basis changed between messages
    for amount, key in (("freight_amount", "_freight_per"), ("loading_amount", "_loading_per")):
        if getattr(new, amount) is not None:  # the basis travels with the amount
            if key in new.spans:
                merged.spans[key] = new.spans[key]
            else:
                merged.spans.pop(key, None)
    return merged


NO_ADVANCE = re.compile(
    r"(no|nahi|nahin|nako|without|zero)\s+(\S+\s+){0,3}(advance|एडवांस|अग्रिम|अॅडव्हान्स)|"
    r"(advance|एडवांस|अग्रिम|अॅडव्हान्स)\s+(\S+\s+){0,4}(nahi|nahin|nako|नहीं|नही|नाही|नको|"
    r"not needed|zaroorat nahi|required nahi|0\s*%)", re.IGNORECASE)


def _advance_requested(text: str) -> bool:
    """They ask for an advance (and it is not 'no advance' / 'advance nahi')."""
    return bool(ADVANCE_ASK.search(text)) and not NO_ADVANCE.search(text)


ADVANCE_ASK = re.compile(r"advance\s*(bhej|send|de|do|chahiye|dena|pay|transfer)|advance payment|"
                         r"pehle\s*(paise|payment)|paise\s*pehle|एडवांस|अॅडव्हान्स|अग्रिम", re.IGNORECASE)
SAME_AS_BEFORE = re.compile(r"same as before|as before|as usual|pehle jaisa|pehle wala|wahi terms|"
                            r"wahi (?:rate|terms)|jaisa pehle|पहले जैसा|आधी सारखं|पूर्वीसारखे", re.IGNORECASE)


def _carry_over(line: QuoteLine, m, th: Thread, w: World, item: Item, limits: Limits,
                infer_unit: bool = True) -> list[str]:
    """Fill gaps a reasonable buyer would fill, and say so (returned rule ids go in the decision).
    - rate_unit: an unlabelled rate that only makes sense in the item's own unit (per-kg would be
      absurdly low against the owner's target) is read in that unit.
    - payment terms: "same as before" takes advance and credit from this supplier's last order.
    GST and freight are never inferred: the supplier must say."""
    notes: list[str] = []
    if (line.rate is not None and line.rate_unit is None and line.sku
            and infer_unit):
        ratio = line.rate / limits.target
        if 0.4 <= ratio <= 2.5:
            line.rate_unit = item.unit
            notes.append("rate_unit_inferred")
    text = (getattr(m, "text", None) or getattr(m, "raw_text", None) or "")
    if SAME_AS_BEFORE.search(text) and line.credit_days is None and line.advance_pct is None:
        last = next((o for o in sorted(w.history, key=lambda o: o["date"], reverse=True)
                     if o["supplier_id"] == th.supplier_id), None)
        terms = (last or {}).get("payment_terms", "")
        mc = re.search(r"(\d+)\s*days? credit", terms)
        ma = re.search(r"(\d+)\s*%\s*advance", terms)
        if mc or ma:
            line.credit_days = int(mc.group(1)) if mc else None
            line.advance_pct = float(ma.group(1)) if ma else None
            notes.append("terms_carried_over")
    return notes


_Q = {
    "gst_included": "kya rate mein GST included hai ya extra?",
    "freight": "freight / delivery charge included hai ya extra?",
    "freight_amount": "freight ka amount kitna hoga?",
    "rate": "rate kya hai?", "rate_unit": "rate kis unit pe hai (kg/tonne/piece)?",
    "qty": "kitni quantity pe ye rate hai?",
    "delivery_date": "delivery kab tak hogi?",
    "item": "kaun sa item / brand / size quote kiya hai?",
    "valid_until": "ye rate abhi bhi valid hai? kab tak?",
    "advance_pct": "kitna advance chahiye (kitne percent)?",
}


_RATE_PER = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(?:/|per|प्रति)\s*(?:-\s*)?(?:ton|tonne|mt|टन|kg|किलो|bag|बैग)", re.IGNORECASE)


def _slip_has_two_rates(text: str) -> bool:
    """Two different "<number> / tonne" figures in one slip: a corrected or alternative rate, not an unreadable one."""
    vals = set()
    for mt in _RATE_PER.finditer(text or ""):
        try:
            vals.add(float(mt.group(1).replace(",", "")))
        except ValueError:
            pass
    return len(vals) >= 2


def _follow_language(th: Thread, m: InboundMessage, readable: bool) -> None:
    """Write back in the language this supplier actually writes. Only a message we could read counts (a text,
    or a voice note/photo that gave a rate): the language of a garbled transcript never changes the thread.
    English is never a reason to switch (a Marathi supplier may write 'Rs 55000 ok')."""
    if m.lang in ("mr", "hi", "hinglish") and m.lang != th.lang and (m.kind == "text" or readable):
        written = m.text or m.raw_text or ""
        if m.lang in ("mr", "hi") and th.lang == "hinglish" and not re.search("[\u0900-\u097f]", written):
            return  # a supplier who writes Hinglish in Latin letters is answered in Hinglish, not Devanagari
        if {m.lang, th.lang} == {"hi", "mr"} and (not _MARKERS[m.lang].search(written) or _MARKERS[th.lang].search(written)):
            return  # J10: Hindi and Marathi share a script and most words; one that carries no word of its own, or still carries a word of the thread's language, is no reason to switch
        th.lang = m.lang  # type: ignore[assignment]


# words that belong to one of the two languages only (case-insensitive not needed: Devanagari)
_MARKERS = {
    "mr": re.compile(r"(?<![ऀ-ॿ])(आहे|आहेत|नाही|नको|किती|लागेल|लागतील|तुम्ही|तुमचा|आमचा|माझा|ठीक आहे|मला|तर|पाहिजे|द्या|होईल|आणि)(?![ऀ-ॿ])"),
    "hi": re.compile(r"(?<![ऀ-ॿ])(है|हैं|हूँ|नहीं|नही|कितना|कितने|लगेगा|लगेगी|आप|आपका|हमारा|मेरा|ठीक है|मुझे|तो|चाहिए|दीजिए|होगा|और|वो|यह|ये)(?![ऀ-ॿ])"),
}

_UNIT_TOKENS = {"mm", "cm", "m", "ft", "inch", "kg", "g", "ltr", "l", "ml", "sqmm"}


def distinguish(names: list[str]) -> list[str] | None:
    """What tells the candidates apart, from their own names: the words each has that not all have, a number
    keeping its unit ("12 mm" / "16 mm"). None when they are not told apart by distinct short labels."""
    toks = [n.split() for n in names]
    common = set.intersection(*(set(t) for t in toks))
    labels = []
    for t in toks:
        out, i = [], 0
        while i < len(t):
            if t[i] not in common:
                out.append(t[i])
                if t[i][:1].isdigit() and i + 1 < len(t) and t[i + 1].lower() in _UNIT_TOKENS:
                    out.append(t[i + 1])
                    i += 1
            i += 1
        labels.append(" ".join(out))
    return labels if all(labels) and len(set(labels)) == len(labels) and all(len(x) <= 24 for x in labels) else None


def attach_candidates(ln, mr, world) -> None:
    """When the matcher abstains, keep its closest catalogue items on the line (spans["_candidates"]) so the
    ask can name them. Code only: the names come from the catalogue."""
    if mr.sku is None and mr.alternatives:
        c = [a["sku"] for a in mr.alternatives[:3] if a.get("sku") in world.catalogue]
        if len(c) >= 2:
            ln.spans["_candidates"] = c


_NUM_TOKENS = re.compile(r"\d[\d,]*(?:\.\d+)?")


def _band_for(state: State, th: Thread, svc: Services, item: Item, history_only: bool = False):
    """The fair-price band for this item: owner's history, the other suppliers' quotes this run, and
    (when those are thin) the dated public market mid-points of the same unit."""
    from molbhav.match.band import build_band, ex_gst, to_item_unit

    w = svc.world
    current = []
    for t in ([] if history_only else state.threads.values()):  # FA50 range check: history only, never other suppliers' (maybe injected) quotes
        q = t.quote
        if t is th or q is None or q.sku != item.sku or q.rate is None or not q.rate_unit:
            continue
        v = to_item_unit(float(q.rate), q.rate_unit, item)
        if v:
            current.append((f"quote:{t.supplier_id}", ex_gst(v, q.gst_included, q.gst_rate, item)))
    band = build_band(item, w.history, current)
    if band is None:
        try:
            from molbhav.world.market import points

            mk = [(r["id"], (r["low"] + r["high"]) / 2) for r in points(item.sku, "Pune")
                  if r["read_in_full"] and r["kind"] == "price" and r["unit"] == item.unit and r["gst"] == "ex"
                  and r["scope"] in ("trade", "retail")]
        except Exception:  # noqa: BLE001  (no market file: no band)
            mk = []
        band = build_band(item, w.history, current + mk)
    return band


NO_RANGE_ASK: set[str] = set()  # msg ids the session flagged as instructions: their numbers are never asked about
RANGE_WIDTH = 0.40  # FA50: any source's rate beyond median +-40% of the item's history is asked, not used
_YES_WORD = re.compile(r"^\W*(?:yes|yeah|yep|y|ok|okay|correct|right|sahi|theek|thik|haan|han|ha|hanji|ji\s*haan|हाँ|हां|हा|हो|होय|ठीक|सही|बरोबर)\b",
                       re.IGNORECASE)
_VOICE_FIELDS = ("rate", "advance_pct", "credit_days")


def _voice_readback(state, th, svc, line, m):
    """FA50: a figure heard in a voice note (Whisper mishears digits with full confidence) is said back and held out of
    the comparison and any accept until the supplier confirms it or types the right one. Asked at most twice, then owner."""
    from dataclasses import asdict

    n = th.asked.get("voice_readback", 0)
    if n >= 2:
        th.status = "handed_to_owner"
        th.voice_pending = None
        return state, _record(state, th, Decision(
            th.thread_id, "hold", "the rate in their voice notes was not confirmed after two read-backs: owner decides",
            ["voice_unconfirmed"], [line.quote_line_id])), []
    figs = {f: float(getattr(line, f)) for f in _VOICE_FIELDS if getattr(line, f, None) is not None}
    th.voice_pending = {"line": asdict(line), "figures": figs, "rate": float(line.rate)}
    th.asked["voice_readback"] = n + 1
    rb = []
    for f, v in figs.items():
        rb.append([f, v, _rupees(v) if f == "rate" else f"{v:g}"])
    th.asks += 1
    th.status = "asked"
    out = _out(state, th, "ask", {"item": svc.world.catalogue[state.requirement.sku].name, "readback": rb,
                                  "unit": line.rate_unit or "", "heard_record": line.quote_line_id, "fields": ["readback"], "questions": [],
                                  "written": False}, svc)
    d = Decision(th.thread_id, "ask", "a rate heard in a voice note is read back before it counts", ["voice_readback"],
                 [line.quote_line_id])
    return state, _record(state, th, d), [out]


def _unit_confirm(state, th, svc, line, literal, item):
    """A rate in a unit that cannot be right (₹56,500 per kg, a tonne price) is never silently re-read in the item's unit:
    the supplier is asked once, in their language, whether they mean the item unit; the rate counts only after a yes (or the rate
    typed again with that unit). Asked at most twice, then the owner decides."""
    from dataclasses import asdict

    n = th.asked.get("unit_confirm", 0)
    if n >= 2:
        th.status = "handed_to_owner"
        th.unit_pending = None
        return state, _record(state, th, Decision(
            th.thread_id, "hold", f"their rate {line.rate:g} per {literal} could not be confirmed as per {item.unit} after two "
            "questions: owner decides", ["unit_unconfirmed", "unit_band_mismatch"], [line.quote_line_id])), []
    held = asdict(line)
    held["rate_unit"] = item.unit
    th.unit_pending = {"line": held, "rate": float(line.rate), "literal": literal, "unit": item.unit}
    th.asked["unit_confirm"] = n + 1
    th.asks += 1
    th.status = "asked"
    out = _out(state, th, "ask", {"item": item.name, "heard_record": line.quote_line_id, "fields": ["unit_confirm"], "questions": [],
                                  "unit_confirm": {"rate": float(line.rate), "rate_text": _rupees(line.rate), "from": literal, "to": item.unit},
                                  "written": False}, svc)
    d = Decision(th.thread_id, "ask", f"their rate {line.rate:g} per {literal} only fits per {item.unit}: asked which they mean, not guessed",
                 ["unit_band_mismatch", "unit_confirm"], [line.quote_line_id])
    return state, _record(state, th, d), [out]


def _not_after(ts, since) -> bool:
    """True when `ts` is the question's own message or older (ISO times; unreadable times do not block)."""
    from datetime import datetime

    if not since or not ts:
        return False
    try:
        return datetime.fromisoformat(str(ts)) <= datetime.fromisoformat(str(since))
    except ValueError:
        return str(ts) <= str(since)


def _resolve_unit_pending(th, m, event, item):
    """The next message settles a pending unit question: a plain yes, or the same rate typed with the item unit, confirms it;
    a different rate replaces it (read as usual). Anything else leaves the question open. Returns lines to use, or None."""
    up = th.unit_pending
    if not up:
        return None
    if _not_after(m.ts, up.get("since")):  # a replayed older message (a restart) never answers a question asked after it came in
        return None
    txt = m.text or m.raw_text or ""
    lines = [ln for ln in (event.lines or []) if ln is not None and ln.rate is not None]
    for ln in lines:
        if abs(float(ln.rate) - up["rate"]) > 0.5:
            th.unit_pending = None  # a different rate: read as usual
            return None
        if ln.rate_unit == item.unit:  # the same figure, now said in the item unit
            th.unit_pending = None
            ln.spans = {**(ln.spans or {}), "_unit_confirmed": True}
            return [ln]
        return None  # the same figure in the same wrong unit: asked again by the ordinary path
    if _YES_WORD.match(txt) and not _rate_numbers(txt):
        th.unit_pending = None
        held = QuoteLine(**up["line"])
        held.spans = {**(held.spans or {}), "_unit_confirmed": True}
        return [held]
    return None


def _resolve_voice_pending(th, m, event):
    """The next message settles a pending read-back: a yes, or the same figure typed, confirms it (the held line is used);
    a different rate typed replaces it. Returns the lines to use, or None to leave the event alone."""
    vp = th.voice_pending
    if not vp:
        return None
    txt = m.text or m.raw_text or ""
    lines = [ln for ln in (event.lines or []) if ln is not None]
    has_rate = any(ln.rate is not None for ln in lines)
    nums = _rate_numbers(txt)
    same = any(abs(vp["rate"] - x) <= 0.5 for x in nums)
    if has_rate and not any(abs(vp["rate"] - float(ln.rate)) <= 0.5 for ln in lines if ln.rate is not None):
        th.voice_pending = None  # they gave a different rate: that one is read as usual
        return None
    if (_YES_WORD.match(txt) and not has_rate) or same:
        th.voice_pending = None
        held = QuoteLine(**vp["line"])
        held.spans = {**(held.spans or {}), "_voice_confirmed": True}
        return [held]
    return None


def _rate_numbers(text: str) -> list[float]:
    from molbhav.negotiate.grounded_intake import digit_stream

    return list(digit_stream(text or ""))


def _price_band(state, th, svc, item, line, m, wide: float | None = None):
    """FS11: a rate outside the fair-price band, a unit mismatch or a 5/6 swap is asked about, in the
    supplier's language, before any counter or accept. Asked once; if they repeat the rate it stands (flagged)."""
    from molbhav.match.band import ask as band_ask
    from molbhav.match.band import check_quote

    band = _band_for(state, th, svc, item, history_only=wide is not None)
    if wide is not None:
        an = _wide_anomaly(line, item, band, wide)
    else:
        an = check_quote(line, item, band, written=(m.text or m.raw_text or None) and _rate_digits(line, m))
    if an is None:
        return None
    if th.asked.get("price_band"):
        th.last_rules = [*th.last_rules, "price_band_confirmed"]
        return None  # asked once: their repeat stands, the owner sees the flag at approval
    th.asked["price_band"] = 1
    text = band_ask(an, line, item.name, th.lang) if (wide is None and an.kind != "out_of_band") else _range_ask(line, item.name, th.lang)  # never tell a supplier our usual range (its top can sit above the walk-away)
    nums = [float(n.replace(",", "")) for n in _NUM_TOKENS.findall(text)]
    th.band = {"kind": an.kind, "numbers": nums, "text": text, "evidence": an.evidence, "lo": an.band.lo,
               "hi": an.band.hi, "median": an.band.median, "n": an.band.n, "basis": an.band.basis,
               "suggested": an.suggested_text}
    out = _out(state, th, "ask", {"item": item.name, "verbatim": text, "questions": [text],
                                  "fields": ["price_band"], "written": False}, svc)
    th.asks += 1
    th.status = "asked"
    d = Decision(th.thread_id, "ask", f"price check ({an.kind}): {an.evidence}", ["price_band", an.kind],
                 [line.quote_line_id])
    return state, _record(state, th, d), [out]


_RANGE_ASK = {
    "en": "{item}: ₹{rate} per {unit} is quite different from what we usually see. Is that right, and is it per {unit}, ex-GST?",
    "hinglish": "{item}: ₹{rate} per {unit} hamare usual rate se kaafi alag hai. Kya ye sahi hai, aur per {unit}, GST alag?",
    "hi": "{item}: ₹{rate} प्रति {unit} हमारे सामान्य रेट से काफ़ी अलग है। क्या यह सही है, और क्या यह प्रति {unit}, GST अलग है?",
    "mr": "{item}: ₹{rate} प्रति {unit} आमच्या नेहमीच्या दरापेक्षा खूप वेगळा आहे. हे बरोबर आहे का, आणि प्रति {unit}, GST वेगळा?",
}


def _range_ask(line, item_name, lang):
    return _RANGE_ASK.get(lang, _RANGE_ASK["en"]).format(item=item_name, rate=_rupees(float(line.rate)),
                                                         unit=line.rate_unit or "unit")


def _wide_anomaly(line, item, band, width):
    """FA50: outside median +-width (a wide band), whatever the cause; None when there is no band or the rate is inside."""
    from molbhav.match.band import Anomaly, ex_gst, to_item_unit

    if band is None or line.rate is None or not line.rate_unit:
        return None
    v = to_item_unit(float(line.rate), line.rate_unit, item)
    if v is None:
        return None
    x = ex_gst(v, line.gst_included, line.gst_rate, item)
    if abs(x - band.median) <= width * band.median:
        return None
    return Anomaly("out_of_band", round(x, 2), band, evidence=f"{x:,.2f} per {item.unit} ex-GST vs the item's usual {band.median:,.2f} "
                   f"(more than {width:.0%} away; {band.n} points)")


def _rate_digits(line, m) -> str | None:
    """The rate as written in the message (for the 5/6 swap test), if it can be found there."""
    txt = m.text or m.raw_text or ""
    dev = "०१२३४५६७८९"
    for tok in re.findall(r"[0-9०-९][0-9०-९,]*(?:\.[0-9०-९]+)?", txt):
        v = tok.translate(str.maketrans(dev, "0123456789")).replace(",", "")
        try:
            if abs(float(v) - float(line.rate)) < 0.01:
                return tok
        except ValueError:
            pass
    return None


def _question(h: RuleHit) -> str:
    qs = [_Q.get(f, f"{f} bataiye") for f in h.fields] or [h.text]
    return "; ".join(qs)


def _heard_rate(th, fields) -> tuple[tuple, str | None]:
    """A rate was read and only its unit is missing: do not ask for the rate again, say what was read."""
    q = th.quote
    if q is not None and q.rate is not None and not q.rate_unit and "rate_unit" in fields:
        return tuple(f for f in fields if f != "rate"), f"₹{_rupees(float(q.rate))}"
    return tuple(fields), None


def _ask(state, th, svc, questions, rules, ql, fields=(), written=False):
    fields, heard = _heard_rate(th, fields)
    th.asks += 1
    for f in fields:
        th.asked[f] = th.asked.get(f, 0) + 1
    th.status = "asked"
    item = svc.world.catalogue[state.requirement.sku]
    facts = {"item": item.name, "questions": questions, "fields": [f for f in fields if f != "written"],
             "written": written, "text_only": bool((state.settings or {}).get("text_only"))}
    if "item" in fields and th.cands and (state.settings or {}).get("candidate_ask"):
        facts["candidates"] = [{"sku": k, "name": svc.world.catalogue[k].name} for k in th.cands
                               if k in svc.world.catalogue]
        labels = distinguish([c["name"] for c in facts["candidates"]])
        if labels:  # name the attribute that differs ("12 mm / 16 mm"), not three long item names
            for c, lab in zip(facts["candidates"], labels, strict=True):
                c["label"] = lab
    if heard:
        facts.update(heard_rate=heard, heard_record=th.quote.quote_line_id, heard_value=th.quote.rate)
    out = [_out(state, th, "ask", facts, svc)]
    d = Decision(th.thread_id, "ask", "needed before pricing: " + " | ".join(questions), rules, ql)
    return state, _record(state, th, d), out


LADDER = (-0.04, 0.0, 0.5)  # offer 1: 4% under target; 2: target; 3: halfway to walk-away


def _ladder(limits: Limits, k: int) -> float:
    """Landed price we offer at counter number k (0-based). Never above the walk-away price."""
    f = LADDER[min(k, len(LADDER) - 1)]
    gap = limits.walk_away - limits.target
    v = limits.target * (1 + f) if f < 0 else limits.target + gap * f
    return round(min(v, limits.walk_away), 2)


WRITTEN = ("Aapka {how} samajh nahi aaya. Kripya {what} text message mein likh dijiye, ya voice "
           "note ya rate slip ki photo bhej dijiye.")
WRITTEN_TEXT = "Aapka {how} padh nahi paaya. Kripya {what} text message mein type karke bhej dijiye."


def _ask_written(state, th, svc, fields, rules, ql):
    """One request, in writing, for what a voice/photo/PDF input left unclear."""
    names = {"rate": "rate", "rate_unit": "rate ka unit", "gst_included": "GST included ya extra",
             "freight": "freight", "freight_amount": "freight amount", "qty": "quantity",
             "delivery_date": "delivery date", "item": "item aur size"}
    fields, _h = _heard_rate(th, fields)
    what = ", ".join(dict.fromkeys(names.get(f, f) for f in fields))
    th.asked["written"] = th.asked.get("written", 0) + 1
    return _ask(state, th, svc, [(WRITTEN_TEXT if (state.settings or {}).get("text_only") else WRITTEN).format(how="message", what=what)], rules, ql,
                tuple(fields), written=True)


def _why(state, th, svc, limits, action: str, rule: str, line: str, **extra) -> dict:
    """FA22: why this number. The inputs (their quote and landed cost, target, walk-away, the best other offer with
    its record, what this supplier conceded before), the rule that set it and one line of arithmetic, all from
    code. Stored on the thread; the live session puts it on the decision event."""
    best = _best_other(state, th, svc)
    comp = None
    if best is not None and best.quote is not None:
        bl = best.landed.total if best.landed and best.landed.complete else _floor_estimate(state, best, svc)
        if bl is not None:
            comp = {"supplier_id": best.supplier_id, "quote_line_id": best.quote.quote_line_id,
                    "landed": round(bl, 2), "complete": bool(best.landed and best.landed.complete),
                    "lower_bound": bool(best.lower_bound),
                    "rate_text": _fmt_rate(best.quote.rate, best.quote.rate_unit),
                    "cited": best.quote.rate in th.cited}
    prof = (getattr(svc, "memory", None) or {}).get(th.supplier_id)
    past = None
    if prof is not None:
        from molbhav.agent.memory import reason_line

        past = reason_line(prof)
    why = {"action": action, "round": th.counters, "of": _max_counters(state), "target": limits.target,
           "walk_away": limits.walk_away, "their_landed": round(th.landed.total, 2) if th.landed else None,
           "lower_bound": bool(th.lower_bound),  # their landed leaves out freight at actual
           "their_rate": _fmt_rate(th.quote.rate, th.quote.rate_unit) if th.quote and th.quote.rate is not None else None,
           "best_other": comp, "past_concession": past, "rule": rule, "arithmetic": line, **extra}
    th.why = why
    return why


def _counter(state, th, svc, item, limits, ids, ql, offer_landed=None):
    w = svc.world
    k = th.counters
    memory_note = None
    if offer_landed is None:
        offer_landed = _v2_offer(state, th, svc, limits, th.landed.total) if _v2(state) else _ladder(limits, k)
        shift, memory_note = (0.0, None)
        prof = (getattr(svc, "memory", None) or {}).get(th.supplier_id)
        if prof is not None and k == 0 and (state.settings or {}).get("supplier_memory") == "use":
            from molbhav.agent.memory import open_shift

            shift, memory_note = open_shift(prof)
            if shift:  # open a little lower with a supplier who has conceded before; never under 90% of target
                offer_landed = round(max(offer_landed * (1 - shift), limits.target * 0.9), 2)
    total = th.landed.total
    if offer_landed >= total * (0.995 if _v2(state) else 1.0):
        return _accept(state, th, svc, f"our next offer {offer_landed:,.2f} is not below their "
                       f"landed {total:,.2f}")
    rate = rate_for_landed(th.quote, w.buyer, item, offer_landed, state.today,
                           allow_actual_freight=th.lower_bound)
    if rate is None:
        th.status = "handed_to_owner"
        return state, _record(state, th, Decision(th.thread_id, "hold", "cannot invert price",
                              ["unknown_field"], ql)), []
    unit = th.quote.rate_unit
    step_note = ""
    raw_rate = rate
    if (state.settings or {}).get("human_step", True):
        from molbhav.negotiate.human import round_down

        r2, st = round_down(rate, unit)
        if st and 0 < r2 < th.quote.rate:  # FA30: a person says 52,400 a tonne; down, so no limit can be passed
            rate = r2
            offer_landed = round(landed_cost(replace(th.quote, rate=rate), w.buyer, item, state.today,
                                             allow_actual_freight=th.lower_bound).total, 2)
            step_note = f"; rounded down to the {st:g} step ({raw_rate:,.2f} -> {rate:,.2f})"
    if not step_note and (state.settings or {}).get("whole_rupees"):
        rate = float(math.floor(rate))  # our own offers are whole rupees, rounded in the buyer's favour
    th.counters += 1
    th.status = "countered"
    th.theirs_at_offer = total
    th.offer = Offer(rate, unit, offer_landed, th.counters)
    from molbhav.negotiate import human

    basis = human.basis_text(th.quote, th.lang) if th.basis_firm else ""  # never basis words that are not settled
    req = state.requirement
    qt = human.qty_text(req.qty, req.unit, th.lang)
    dt = human.date_text(req.need_by, th.lang) if req.need_by else None
    facts = {"item": item.name,
             "offer_text": human.rate_text(rate, unit, th.lang) + (f", {basis}" if basis else ""), "offer_value": rate,
             "terms_text": human.terms_line(qt, dt, th.lang), "terms_qty": qt, "terms_qty_value": req.qty,
             "terms_date": dt, "terms_date_iso": req.need_by, "register": human.register(th.quote_text),
             "offer_record": f"limit:{item.sku}",
             "their_text": _fmt_rate(th.quote.rate, th.quote.rate_unit),
             "their_value": th.quote.rate, "their_record": th.quote.quote_line_id}
    best = _best_other(state, th, svc)
    if best is not None:
        bl = best.landed.total if best.landed and best.landed.complete else (
            _floor_estimate(state, best, svc))
        if bl is not None and bl < total:
            # one unit per message: their rate in the unit THIS supplier uses, converted in code from the catalogue's
            # factors (the claim still points at the original quote record and is checked against the conversion)
            same = best.quote.rate_unit == th.quote.rate_unit
            conv = convert_rate(best.quote.rate, best.quote.rate_unit or "", th.quote.rate_unit or "", item)
            if conv is not None:
                basis_c = _basis_words(best.quote)
                th.cited.append(best.quote.rate)
                th.cited.append(conv)
                facts.update(competitor_text=(_citable_quote(best) if same else
                                              human.rate_text(conv, th.quote.rate_unit, th.lang)
                                              + (f", {human.basis_text(best.quote, th.lang)}" if basis_c else "")),
                             competitor_value=conv, competitor_record=best.quote.quote_line_id)
    f = LADDER[min(k, len(LADDER) - 1)]
    gap = limits.walk_away - limits.target
    if memory_note and shift:
        rule, calc = "supplier memory shift", (f"ladder step {k + 1} landed shifted {shift * 100:.1f}% lower, "
                                               f"not under 90% of target {limits.target:,.0f}")
    elif f < 0:
        rule, calc = "opening below target", f"{limits.target:,.0f} x (1 - {abs(f) * 100:g}%) = {limits.target * (1 + f):,.2f}"
    elif f == 0:
        rule, calc = "target", f"landed {limits.target:,.2f} = the owner's target"
    else:
        rule, calc = "halfway to walk-away", (f"{limits.target:,.0f} + {f * 100:g}% x ({limits.walk_away:,.0f} - "
                                               f"{limits.target:,.0f}) = {limits.target + gap * f:,.2f}")
    if _v2(state) and not (memory_note and shift):
        rule, calc = ("opening below target" if k == 0 else "40% of the way to their price",
                      f"landed offer {offer_landed:,.2f} against their {total:,.2f}")
    elif offer_landed != _ladder(limits, k) and not (memory_note and shift):
        rule, calc = "open below their quote", f"4% under their landed {total:,.2f} = {offer_landed:,.2f}"
    cap = (f"; their rate {_fmt_rate(th.quote.rate, th.quote.rate_unit)} -> ours {_fmt_rate(rate, unit)} on their terms"
           + step_note)
    _why(state, th, svc, limits, "counter", rule,
         f"landed {total:,.2f} (theirs) -> {offer_landed:,.2f} (ours): {calc}{cap}",
         our_landed=offer_landed, our_rate=_fmt_rate(rate, unit))
    out = [_out(state, th, "counter", facts, svc)]
    d = Decision(th.thread_id, "counter",
                 f"their landed {total:,.2f} {'>' if total > limits.target else '<='} target {limits.target:,.2f}"
                 f"{'' if total > limits.target else ' (still countered: a lower price is asked first)'}; offer {k + 1} of "
                 f"{_max_counters(state)} at landed {offer_landed:,.2f} = {_fmt_rate(rate, unit)}"
                 + (f"; {memory_note}: opening {shift * 100:.1f}% lower" if memory_note and shift else ""),
                 [*ids, "supplier_memory"] if memory_note and shift else ids, ql)
    return state, _record(state, th, d), out


def _floor_estimate(state: State, t: Thread, svc: Services) -> float | None:
    """A lower bound on what thread `t` will cost, from what it has said so far (freight that
    is not known yet counts as 0). None if its GST status or rate is unknown."""
    q = t.quote
    if q is None or q.sku is None or q.gst_included is None or q.rate is None or not q.rate_unit:
        return None
    probe = copy.copy(q)
    probe.freight = probe.freight or "included"
    if probe.freight in ("extra_actual", "extra_fixed") and probe.freight_amount is None:
        probe.freight_amount = 0.0
    lc = landed_cost(probe, svc.world.buyer, svc.world.catalogue[state.requirement.sku],
                     state.today, allow_actual_freight=True)
    return lc.total if lc.complete else None


def _cheaper_elsewhere(state: State, th: Thread, svc: Services) -> Thread | None:
    """Another live thread that is, or could still turn out to be, cheaper than this one: a firm
    complete quote below ours, or a quote still missing an answer whose known part is already
    below ours."""
    mine = th.landed.total if th.landed else None
    if mine is None:
        return None
    best, best_v = None, None
    for t in state.threads.values():
        if t is th or t.lower_bound or t.status in {"declined", "held", "handed_to_owner",
                                                    "standby", "deal_ready", "walked"}:
            continue  # (a lower-bound quote can never be accepted, so it cannot be the better one)
        if t.landed and t.landed.complete and not t.lower_bound:
            v = t.landed.total
        else:
            v = _floor_estimate(state, t, svc)
        if v is not None and v < mine - 0.01 and (best_v is None or v < best_v):
            best, best_v = t, v
    return best


def _accept_or_standby(state, th, svc, why):
    """Do not commit to the first supplier inside the limits while a cheaper one is still being
    negotiated: park this one; `finalize` takes the best parked quote if nothing better lands."""
    if th.rate_unconfirmed:
        # the rate was read from a blurry photo/scan: usable to rank, not to accept
        if not th.asked.get("confirm_rate"):
            th.asked["confirm_rate"] = 1
            return _ask_written(state, th, svc, ["rate"], ["rate_unconfirmed"],
                                [th.quote.quote_line_id])
        th.status = "handed_to_owner"
        return state, _record(state, th, Decision(
            th.thread_id, "hold", "the rate was read from a photo or scan only approximately and "
            "has not been confirmed in writing; the owner decides", ["rate_unconfirmed"],
            [th.quote.quote_line_id])), []
    if th.lower_bound:
        # never accept a price that leaves out a charge: keep it as an alternative
        th.status = "standby"
        d = Decision(th.thread_id, "wait",
                     f"{why}; but freight at actual is not priced, so this is only a lower bound "
                     "and is kept as an alternative, not accepted",
                     ["freight_at_actual_excluded"], [th.quote.quote_line_id])
        return state, _record(state, th, d), []
    better = _cheaper_elsewhere(state, th, svc)
    if better is None:
        return _accept(state, th, svc, why)
    th.status = "standby"
    d = Decision(th.thread_id, "wait",
                 f"{why}; but {better.supplier_id} looks cheaper and is still in play: this "
                 "quote is kept in reserve",
                 ["cheaper_elsewhere"], [th.quote.quote_line_id])
    return state, _record(state, th, d), []


def alternatives(state: State, winner: Thread | None = None) -> list[dict]:
    """Quotes the owner should see next to the deal: lower bounds with the field they lack."""
    out = []
    for t in state.threads.values():
        if t is winner or not t.lower_bound or not t.landed or not t.quote:
            continue
        if t.status in {"declined", "held", "handed_to_owner", "walked"}:
            continue
        out.append({"supplier_id": t.supplier_id, "landed_per_unit_lower_bound": t.landed.total,
                    "missing": "freight amount (extra at actual)", "trail": t.landed.trail, "trail_rows": getattr(t.landed, "trail_rows", [])})
    return out


def finalize(state: State, svc: Services):
    """No supplier closed: take the best complete quote kept in reserve. A lower-bound quote is
    never accepted; if only those remain the owner decides and sees them as alternatives."""
    if state.done:
        return state, None, []
    parked = [t for t in state.threads.values()
              if t.status == "standby" and t.landed and not t.lower_bound]
    state.step += 1
    if parked:
        best = min(parked, key=lambda t: t.landed.total)
        res = _accept(state, best, svc, "the cheaper offers did not close; best remaining "
                      f"complete quote {best.landed.total:,.2f}")
        if float((state.settings or {}).get("stage_timebox_s") or 0) > 0:  # stage round only: the next-best offer is tried when the best cannot be accepted
            rest = sorted((t for t in parked if t is not best), key=lambda t: t.landed.total)
            while res[1] is not None and res[1].action == "hold" and rest:
                best = rest.pop(0)
                res = _accept(state, best, svc, "the cheaper offer could not be accepted; best remaining "
                              f"complete quote {best.landed.total:,.2f}")
        return res
    alts = alternatives(state)
    if not alts:
        return state, None, []
    a = min(alts, key=lambda x: x["landed_per_unit_lower_bound"])
    th = next(t for t in state.threads.values() if t.supplier_id == a["supplier_id"])
    d = Decision(th.thread_id, "hold",
                 f"no complete quote: the best is {a['supplier_id']} at "
                 f"{a['landed_per_unit_lower_bound']:,.2f} per unit but its freight is at actual "
                 "and unpriced; the owner decides", ["freight_at_actual_excluded"],
                 [th.quote.quote_line_id])
    th.status = "alt_only"  # still listed as an alternative for the owner
    return state, _record(state, th, d), []


def freight_allowance(world, item, supplier_id: str, qty_unit_ok: bool = True) -> tuple[float | None, str]:
    """FA35: what freight "at actual" is likely to add per item unit, from the owner's own past orders: the 75th
    percentile of freight / quantity over orders of this unit (this supplier's when it has two or more, else everyone's).
    Computed in code; (None, why) when the history gives nothing."""
    rows = []
    for o in world.history:
        ln = (o.get("lines") or [{}])[0]
        if o.get("freight") and ln.get("unit") == item.unit and ln.get("qty"):
            rows.append((o.get("supplier_id"), float(o["freight"]) / float(ln["qty"])))
    mine = [v for sid, v in rows if sid == supplier_id]
    pool, whose = (mine, f"{supplier_id}'s past orders") if len(mine) >= 2 else (
        [v for _s, v in rows], "all past orders")
    if not pool:
        return None, f"no past freight on record per {item.unit}"
    pool = sorted(pool)
    p75 = pool[min(len(pool) - 1, round(0.75 * (len(pool) - 1)))]
    return round(p75, 2), f"75th percentile of freight per {item.unit} over {len(pool)} of {whose}"


def _lower_bound_check(state, th, svc, item, lim):
    """FA35: a landed price that leaves out freight at actual is accepted only if it stays inside walk-away once a
    freight allowance (from history, recorded) is added; otherwise the owner decides, with the numbers. None = ok."""
    allow, basis = freight_allowance(svc.world, item, th.supplier_id)
    total = th.landed.total
    if allow is not None and total + allow <= lim.walk_away:
        th.freight_allowance = allow
        state.log.append({"step": state.step, "thread": th.thread_id, "supplier": th.supplier_id,
                          "action": "freight_allowance", "rules": ["freight_allowance_checked"],
                          "reason": f"lower bound {total:,.2f} + freight allowance {allow:,.2f} ({basis}) = "
                                    f"{total + allow:,.2f} <= walk-away {lim.walk_away:,.2f}"})
        return None
    th.status = "handed_to_owner"
    why = (f"landed {total:,.2f} leaves out freight at actual; with a freight allowance of {allow:,.2f} ({basis}) it is "
           f"{total + allow:,.2f}, over walk-away {lim.walk_away:,.2f}" if allow is not None else
           f"landed {total:,.2f} leaves out freight at actual and the history gives no freight to add ({basis})")
    return state, _record(state, th, Decision(
        th.thread_id, "hold", f"{why}: not accepted; ask them for the freight figure or the owner decides",
        ["lower_bound_over_walk_away" if allow is not None else "lower_bound_no_freight_history"],
        [th.quote.quote_line_id])), []


def _accept(state, th, svc, why):
    item = svc.world.catalogue[state.requirement.sku]
    if th.rate_unconfirmed:  # every route to an accept passes here: only a confirmed rate counts
        th.status = "handed_to_owner"
        return state, _record(state, th, Decision(
            th.thread_id, "hold", "the rate is unconfirmed (read from a photo or scan); the owner "
            "decides", ["rate_unconfirmed"], [th.quote.quote_line_id] if th.quote else [])), []
    if th.unread_price and th.two_rates:  # a slip that was read but shows two rates: asked which, never "could not be read"
        th.status = "handed_to_owner"
        return state, _record(state, th, Decision(
            th.thread_id, "hold", "their latest slip shows two different rates, so the price on record may be stale; "
            "the owner decides whether to ask which one applies, drop them or keep the last confirmed price",
            ["slip_two_rates"], [th.quote.quote_line_id] if th.quote else [])), []
    if th.unread_price:  # their latest voice/photo reply is unread: no deal is raised or kept on it
        th.status = "handed_to_owner"
        return state, _record(state, th, Decision(
            th.thread_id, "hold", "their latest voice/photo reply could not be read, so the price on "
            "record may be stale; the owner decides whether to ask again, drop them or keep the "
            "last confirmed price", ["latest_voice_unread"],
            [th.quote.quote_line_id] if th.quote else [])), []
    q, lim = th.quote, svc.world.limits(state.requirement.sku)
    r = rate_in_item_unit(q, item) if q else None
    if (q is None or q.sku != state.requirement.sku or th.landed is None or not th.landed.complete
            or r is None or not IMPLAUSIBLE_BELOW <= r / lim.target <= IMPLAUSIBLE_ABOVE):
        # never state a price we cannot back with a matched, complete, plausible quote line
        th.status = "handed_to_owner"
        d = Decision(th.thread_id, "hold", "cannot accept: no matched, complete, plausible rate "
                     "on record", ["implausible_rate"], [q.quote_line_id] if q else [])
        return state, _record(state, th, d), []
    dd, nb = q.delivery_date, state.requirement.need_by  # FA40: a delivery date is never carried into a deal unchecked
    if dd and (dd < state.today or (nb and dd > nb)):
        th.status = "handed_to_owner"
        why_d = (f"their delivery date {dd} is before today ({state.today}): probably misread" if dd < state.today
                 else f"their delivery date {dd} is after your need-by {nb}")
        return state, _record(state, th, Decision(
            th.thread_id, "hold", why_d + "; the owner decides", ["delivery_date_past" if dd < state.today else "need_by"],
            [q.quote_line_id])), []
    if th.lower_bound:
        held = _lower_bound_check(state, th, svc, item, lim)
        if held is not None:
            return held
    th.status = "deal_ready"
    _why(state, th, svc, svc.world.limits(state.requirement.sku), "accept", why,
         f"landed {th.landed.total:,.2f} vs target {lim.target:,.2f} / walk-away {lim.walk_away:,.2f}: {why}",
         our_rate=_fmt_rate(q.rate, q.rate_unit))
    if not (state.settings or {}).get("defer_accept"):
        # (live sessions defer: the session picks the purchase order once every thread has had
        # its say, and keeps reading replies meanwhile)
        state.done, state.po_supplier = True, th.supplier_id
    rate, unit = th.quote.rate, th.quote.rate_unit
    # accepting commits us to their price: it becomes our offer on record (claim check verifies)
    th.offer = Offer(rate, unit, th.landed.total, th.counters + 1)
    facts = {"item": item.name, "offer_text": _fmt_rate(rate, unit), "offer_value": rate,
             "offer_record": f"limit:{item.sku}"}
    from molbhav.negotiate import human

    nb = state.requirement.need_by  # FA40b: the buyer's delivery term goes out with the acceptance, no extra round
    if nb and not th.quote.delivery_date and human.date_text(nb, th.lang):
        facts.update(deliver_by_text=human.date_text(nb, th.lang), deliver_by_iso=nb)
    out = [_out(state, th, "accept", facts, svc)]
    rules = ["freight_at_actual_excluded"] if th.lower_bound else []
    if not th.basis_firm:
        rules.append("basis_not_firm")
        why += " (the GST/freight basis changed between their messages and is not settled: provisional)"
    if th.lower_bound:
        why += " (freight at actual is NOT included: the owner must confirm it)"
    d = Decision(th.thread_id, "accept_pending_approval", why, rules, [th.quote.quote_line_id])
    return state, _record(state, th, d), out


def all_terminal(state: State) -> bool:
    return state.done or all(t.status in TERMINAL for t in state.threads.values())
