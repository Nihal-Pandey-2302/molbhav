"""Landed cost per unit of the item's own unit, GST included. Plain Python, Decimal inside, every
step in `trail`. A language model never touches these numbers.

Conventions (stated here so the tests and the owner can check them):
- `rate` is per `rate_unit`; `Item.to_unit[u]` is how many item units one `u` is (kg -> 0.001
  tonne), so a per-u rate becomes a per-item-unit rate by dividing by that factor.
- Freight and loading amounts are rupee totals for the whole quantity, spread over the quantity
  in item units, taken as quoted (no GST added on top), unless `spans["_freight_per"]` /
  `spans["_loading_per"]` = {"unit": u} says the amount is per `u`: then it is converted to the
  item's unit like a rate (200 per tonne on a brass-priced item is 200 / 0.238 per brass).
- An advance is paid `lead_days` (today to delivery) early and costs the buyer's cost of money for
  that time; credit on the balance after delivery is worth the same rate for `credit_days`.
- Freight "extra at actual" with no amount is incomplete, unless `allow_actual_freight` is set: then
  freight is excluded and the trail says the result is a lower bound (the caller must flag it).
- Terms not stated at all (no advance, no credit) are treated as payment on delivery, and the
  trail says so. GST status and freight are never assumed: they make the line incomplete.
"""

from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from molbhav.contracts import Buyer, Item, LandedCost, QuoteLine

D = Decimal
PAISE = D("0.01")


def _q(x: Decimal) -> Decimal:
    return x.quantize(PAISE, rounding=ROUND_HALF_UP)


def _m(x) -> str:
    """Money as the owner reads it in the trail: ₹ and thousands separators, paise only when there are some."""
    d = Decimal(str(x))
    return f"₹{d:,.0f}" if d == d.to_integral_value() else f"₹{d:,.2f}"


def _factor(unit: str, item: Item) -> Decimal | None:
    if unit == item.unit:
        return D(1)
    f = item.to_unit.get(unit)
    return D(str(f)) if f else None


def _conv(f: Decimal, unit: str, item_unit: str) -> str:
    """A unit conversion as a reader would do it: multiply by how many of this unit are in one item unit
    ("x 1,000 kg per tonne") when that is a whole number, else divide by the factor."""
    m = Decimal(1) / f
    if m == m.to_integral_value():
        return f"x {int(m):,} {unit} per {item_unit}"
    return f"/ {f}"


def landed_cost(line: QuoteLine, buyer: Buyer, item: Item, today: str | None = None,
                allow_actual_freight: bool = False) -> LandedCost:
    trail: list[str] = []
    rows: list[dict] = []
    missing: list[str] = []
    zero = 0.0

    def T(text: str, step: str, label: str, amount: Decimal | None = None, op: str | None = None,
          detail: str | None = None, per_unit: bool = True) -> None:
        """One trail line and its structured twin, in the same place so the two never drift apart: `amount` is the
        very Decimal the ledger used, as a string (display only; the UI never re-derives it)."""
        trail.append(text)
        rows.append({"step": step, "label": label, "detail": detail if detail is not None else text,
                     "amount": None if amount is None else str(amount), "op": op,
                     "unit": item.unit if amount is not None and per_unit else None})

    def done(lc: LandedCost) -> LandedCost:
        lc.trail_rows = rows
        return lc

    def fail() -> LandedCost:
        return done(LandedCost(line.quote_line_id, item.sku, item.unit, zero, zero, zero, zero, zero,
                               zero, False, missing, trail))

    # ---- base rate in the item's unit
    if line.rate is None or line.rate_unit is None:
        missing.append("rate" if line.rate is None else "rate_unit")
    rate_f = _factor(line.rate_unit, item) if line.rate_unit else None
    if line.rate_unit and rate_f is None:
        missing.append(f"unit_conversion:{line.rate_unit}->{item.unit}")
    if line.gst_included is None:
        missing.append("gst_included")
    if missing:
        T(f"cannot price yet: missing {', '.join(missing)}", "note", "cannot price yet")
        return fail()

    rate = D(str(line.rate)) / rate_f  # type: ignore[operator]
    if line.rate_unit != item.unit:
        T(f"rate {_m(line.rate)} per {line.rate_unit} {_conv(rate_f, line.rate_unit, item.unit)} = {_m(_q(rate))} per {item.unit}",
          "rate", "Rate", _q(rate), None)
    else:
        T(f"rate {_m(_q(rate))} per {item.unit}", "rate", "Rate", _q(rate), None)
    g = D(str(line.gst_rate if line.gst_rate is not None else item.gst_rate))
    if line.gst_included:
        base = _q(rate / (1 + g))
        gst = _q(rate) - base
        T(f"GST {g:.0%} included: base {_m(_q(rate))} / {1 + g} = {_m(base)}; gst {_m(gst)}",
          "gst", "GST included in the rate", gst, None)
    else:
        base = _q(rate)
        gst = _q(base * g)
        T(f"GST {g:.0%} extra: gst = {_m(base)} x {g} = {_m(gst)}", "gst", "GST extra", gst, "+")

    # ---- quantity in item units (needed to spread rupee totals)
    qty_iu: Decimal | None = None
    if line.qty is not None and line.qty_unit:
        qf = _factor(line.qty_unit, item)
        qty_iu = D(str(line.qty)) * qf if qf else None

    def spread(amount: float, label: str, key: str = "", step: str = "freight") -> Decimal | None:
        basis = line.spans.get(key) if key else None
        if isinstance(basis, dict) and basis.get("unit"):  # "Rs 200 per tonne", not a total
            f = _factor(basis["unit"], item)
            if f is None:
                missing.append(f"unit_conversion:{basis['unit']}->{item.unit}")
                return None
            per = _q(D(str(amount)) / f)
            T(f"{label} {_m(amount)} per {basis['unit']} {_conv(f, basis['unit'], item.unit)} = {_m(per)} per {item.unit}",
              step, label.split(" (")[0].capitalize(), per, "+")
            return per
        if qty_iu is None or qty_iu <= 0:
            missing.append("qty")
            return None
        per = _q(D(str(amount)) / qty_iu)
        T(f"{label} {_m(amount)} / {qty_iu.normalize()} {item.unit} = {_m(per)} per {item.unit}",
          step, label.split(" (")[0].capitalize(), per, "+")
        return per

    # ---- freight
    freight = D(0)
    lower_bound = False
    if line.freight is None:
        missing.append("freight")
    elif line.freight in ("included", "buyer_pickup"):
        T("freight included in rate" if line.freight == "included"
          else "buyer picks up: no supplier freight (own transport not modelled)", "freight",
          "Freight included in the rate" if line.freight == "included" else "Buyer picks up")
    else:  # extra_fixed / extra_actual
        if line.freight_amount is None and allow_actual_freight and line.freight == "extra_actual":
            T("freight extra at actual, amount not known: left out, so this landed "
              "cost is a lower bound", "freight", "Freight at actual, left out (lower bound)")
            lower_bound = True
        elif line.freight_amount is None:
            missing.append("freight_amount")
            T(f"freight {line.freight}: amount not given", "freight", "Freight amount not given")
        else:
            f = spread(line.freight_amount, f"freight ({line.freight})", "_freight_per")
            freight = f if f is not None else D(0)

    # ---- loading
    loading = D(0)
    if line.loading_amount:
        ld = spread(line.loading_amount, "loading", "_loading_per", "loading")
        loading = ld if ld is not None else D(0)
    else:
        T("loading: none quoted, taken as 0", "loading", "No loading quoted")

    if missing:
        T(f"cannot price yet: missing {', '.join(dict.fromkeys(missing))}", "note", "cannot price yet")
        missing[:] = list(dict.fromkeys(missing))
        return fail()

    subtotal = base + gst + freight + loading
    T(f"before terms: {_m(base)} + {_m(gst)} + {_m(freight)} + {_m(loading)} = {_m(subtotal)}",
      "subtotal", "Before payment terms", subtotal, "=")

    # ---- payment terms at the buyer's cost of money
    c = D(str(buyer.cost_of_money_pct_per_month)) / 100
    adv = D(str(line.advance_pct or 0)) / 100
    credit_days = line.credit_days or 0
    terms = D(0)
    if adv > 0:
        if not (line.delivery_date and today):
            missing.append("delivery_date")
            T("advance quoted but no delivery date: cannot value it", "note", "advance cannot be valued")
            return fail()
        lead = (date.fromisoformat(line.delivery_date) - date.fromisoformat(today)).days
        lead = max(lead, 0)
        cost = _q(subtotal * adv * c * D(lead) / 30)
        T(f"advance {adv:.0%} paid {lead} days early: {_m(subtotal)} x {adv} x {c} x "
          f"{lead}/30 = {_m(cost)}", "advance", "Cost of the advance", cost, "+")
        terms += cost
    if credit_days:
        val = _q(subtotal * (1 - adv) * c * D(credit_days) / 30)
        T(f"credit {credit_days} days on balance: -({_m(subtotal)} x {1 - adv} x {c} x "
          f"{credit_days}/30) = -{_m(val)}", "credit", "Value of the credit", val, "-")
        terms -= val
    if not adv and not credit_days:
        T("terms not stated: treated as payment on delivery", "terms", "Payment on delivery")
    total = subtotal + terms
    T(f"landed = {_m(subtotal)} + ({_m(terms)}) = {_m(total)}", "landed", "Landed cost", total, "=")
    return done(LandedCost(line.quote_line_id, item.sku, item.unit, float(base), float(gst),
                           float(freight), float(loading), float(terms), float(total), True, [], trail,
                           lower_bound))


def rate_for_landed(line: QuoteLine, buyer: Buyer, item: Item, target_total: float,
                    today: str | None = None, allow_actual_freight: bool = False) -> float | None:
    """The rate, in the line's own rate unit, whose landed total is `target_total` (everything
    else in the quote unchanged). Bisection on a monotonic function; None if the line is
    incomplete. Used so a counter is stated in the supplier's own terms, computed in code."""
    import copy

    probe = copy.copy(line)
    probe.rate = 1.0
    if not landed_cost(probe, buyer, item, today, allow_actual_freight).complete:
        return None
    lo, hi = 0.0, float(line.rate or 1.0) * 4 + 1
    for _ in range(80):
        mid = (lo + hi) / 2
        probe.rate = mid
        if landed_cost(probe, buyer, item, today, allow_actual_freight).total < target_total:
            lo = mid
        else:
            hi = mid
    # the largest paise-rounded rate that does not exceed the target: never a paisa over it
    import math

    return math.floor(lo * 100) / 100
