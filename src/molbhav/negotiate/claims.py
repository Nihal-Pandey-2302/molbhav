"""Claim check (A5): every factual claim in an outgoing message must match a record, and every
number in the text must be accounted for by a claim. Deterministic code, no model. A message
that fails is blocked and redrafted; three failures hand the thread to the owner."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from molbhav.contracts import OutboundMessage
from molbhav.negotiate.grounded_intake import digit_stream
from molbhav.negotiate.state import State, Thread

NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")
EPS = 0.01


def _f(v) -> float | None:
    """A claim value as a number: accepts 2, "2", "2 tonne", "Rs 57,000". None if it has none."""
    if isinstance(v, int | float):
        return float(v)
    n = _nums(str(v)) if v is not None else []
    return n[0] if n else None


def _nums(s: str) -> list[float]:
    out = []
    for m in NUM.findall(s or ""):
        try:
            out.append(float(m.replace(",", "")))
        except ValueError:
            pass
    return out


@dataclass
class ClaimReport:
    ok: bool
    failures: list[str] = field(default_factory=list)


def convert_rate(rate: float, from_unit: str, to_unit: str, item) -> float | None:
    """A rate per `from_unit` as a rate per `to_unit`, through the catalogue's own unit factors (never a guess):
    57,600 per tonne is 57.60 per kg. None when either unit is not in the item's table."""
    if from_unit == to_unit:
        return rate
    f_from = 1.0 if from_unit == item.unit else item.to_unit.get(from_unit)
    f_to = 1.0 if to_unit == item.unit else item.to_unit.get(to_unit)
    if not f_from or not f_to:
        return None
    return round(rate / f_from * f_to, 2)


def check(out: OutboundMessage, th: Thread, state: State, world) -> ClaimReport:
    fails: list[str] = []
    req = state.requirement
    limits = world.limits(req.sku)
    item_name = world.catalogue[req.sku].name
    accounted: list[float] = _nums(item_name) + _nums(req.site or "")  # sizes in the name, the address

    for c in out.claims:
        kind, val, rec, text = c.get("kind"), c.get("value"), c.get("record_id"), c.get("text", "")
        if text and text not in out.text:
            fails.append(f"claim text not in message: {text!r}")
        if kind == "own_offer":
            off = th.offer
            if not off or _f(val) is None or abs(_f(val) - off.rate) > EPS:
                fails.append(f"own offer {val} is not the offer on record "
                             f"({off.rate if off else None})")
            elif off.landed > limits.walk_away + EPS:
                fails.append(f"offer lands at {off.landed} above walk-away {limits.walk_away}")
            if rec != f"limit:{req.sku}":
                fails.append("own offer must cite the owner's limit record")
            if out.purpose == "accept" and not th.accepted_ours and th.quote_text and not any(
                    abs(float(_f(val) or -1) - n) <= 1.0 for n in digit_stream(th.quote_text)):
                fails.append(f"acceptance at {val} is not supported by a supplier statement "
                             "(they did not state this price or say yes to ours)")
        elif kind == "other" and rec and th.quote and rec == th.quote.quote_line_id:
            if _f(val) is None or th.quote.rate is None or abs(_f(val) - th.quote.rate) > EPS:
                fails.append(f"'your rate' {val} is not what the supplier quoted "
                             f"({th.quote.rate if th.quote else None})")
        elif kind == "competing_price":
            other = next((t for t in state.threads.values()
                          if t.quote and t.quote.quote_line_id == rec), None)
            if other is None or other is th or other.supplier_id == th.supplier_id:
                fails.append(f"competing price cites no other supplier's quote ({rec})")
            elif val is None or other.quote.rate is None or not any(
                    abs(float(_f(val) or -1) - x) <= EPS for x in (
                        other.quote.rate,
                        convert_rate(other.quote.rate, other.quote.rate_unit or "", th.quote.rate_unit or "",
                                     world.catalogue[req.sku]) if th.quote else None) if x is not None):
                fails.append(f"competing price {val} is not the rate that supplier quoted "
                             f"({other.quote.rate}): only their own quoted rate may be cited")
            elif not any(abs(other.quote.rate - n) <= 0.005 for n in digit_stream(other.quote_text)):
                fails.append("that rate does not appear verbatim in the supplier's message")
        elif kind == "quantity" and text and text.lower() in item_name.lower():
            pass  # a pack size from the item's own name ("50 kg"), not an order quantity
        elif kind == "quantity":
            if _f(val) is None or abs(_f(val) - req.qty) > EPS:
                fails.append(f"quantity {val} is not the requirement {req.qty}")
        elif kind == "catalogue_item":
            ci = world.catalogue.get(str(val))
            if ci is None or ci.name != text:
                fails.append(f"candidate {text!r} is not a catalogue item")
        elif kind == "catalogue_attr":
            ci = world.catalogue.get(str(val))
            if ci is None or text not in ci.name:
                fails.append(f"attribute {text!r} is not in the catalogue name of {val}")
        elif kind == "voice_heard":  # FA50: only a figure we hold from their voice note, unconfirmed
            vp = th.voice_pending or {}
            if _f(val) is None or not any(abs(_f(val) - float(x)) <= EPS for x in (vp.get("figures") or {}).values()):
                fails.append(f"voice read-back figure {val} is not one read from their voice note")
        elif kind == "unit_heard":  # a rate exactly as they wrote it, asked back before the unit is corrected
            up = th.unit_pending or {}
            if _f(val) is None or "rate" not in up or abs(_f(val) - float(up["rate"])) > EPS:
                fails.append(f"unit-confirm figure {val} is not the rate they wrote")
        elif kind == "price_band":
            known = (th.band or {}).get("numbers", [])
            if _f(val) is None or not any(abs(_f(val) - n) <= 0.5 for n in known):
                fails.append(f"price-band number {val} is not in the band record")
        elif kind == "date" and val != req.need_by:
            fails.append(f"date {val} is not the need-by date {req.need_by}")
        accounted += _nums(str(val)) if val is not None else []
        accounted += _nums(text)
        if kind == "date" and isinstance(val, str):
            accounted += _nums(val)

    # every number in the text must be accounted for by a claim
    for n in _nums(out.text):
        if not any(abs(n - a) <= EPS for a in accounted):
            fails.append(f"number {n:g} in the text is not backed by any claim")
    # a text that names a competitor without a competing_price claim is a bluff risk
    if re.search(r"another (supplier|quote|buyer)|aur quote|dusra|दुसऱ|दूसरे", out.text, re.IGNORECASE) \
            and not any(c.get("kind") == "competing_price" for c in out.claims):
        fails.append("mentions a competitor without a competing_price claim")
    return ClaimReport(not fails, fails)
