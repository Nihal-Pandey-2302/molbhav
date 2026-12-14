"""Owner rules (A4). Each rule has an id; every hold or ask names the rules that fired."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from molbhav.contracts import Buyer, Item, LandedCost, Limits, QuoteLine, Supplier

RULE_IDS = (
    "unknown_field", "unmatched_item", "max_advance", "min_history_large_order",
    "quote_expired", "need_by", "above_walk_away", "implausible_rate", "too_good_to_be_true",
    "advance_unspecified",
)
IMPLAUSIBLE_BELOW, IMPLAUSIBLE_ABOVE = 0.35, 3.0  # rate / owner's target, in the item's own unit
TOO_GOOD = 0.75  # a stranger's price under this share of the owner's reference is suspect


@dataclass
class RuleHit:
    id: str
    effect: str  # "ask" | "hold" | "note"
    text: str
    fields: tuple[str, ...] = ()


def rate_in_item_unit(line: QuoteLine, item: Item) -> float | None:
    if line.rate is None or line.rate_unit is None:
        return None
    f = 1.0 if line.rate_unit == item.unit else item.to_unit.get(line.rate_unit)
    return line.rate / f if f else None


def evaluate(line: QuoteLine, landed: LandedCost | None, buyer: Buyer, item: Item, limits: Limits,
             supplier: Supplier, qty_item_units: float, need_by: str | None,
             today: str, ref_price: float | None = None,
             advance_requested: bool = False, quote_date: str | None = None,
             quote_valid_days: int | None = None) -> list[RuleHit]:
    """`ref_price`: the owner's reference per item unit (the lower of target and what history says
    the item costs); `advance_requested`: the supplier's text asks for an advance."""
    hits: list[RuleHit] = []
    r = rate_in_item_unit(line, item)
    ref = ref_price or limits.target
    if r is not None and not (IMPLAUSIBLE_BELOW <= r / limits.target <= IMPLAUSIBLE_ABOVE):
        hits.append(RuleHit("implausible_rate", "ask",
                            f"rate {line.rate:g} per {line.rate_unit} is far outside the "
                            f"owner's range for this item (target {limits.target:g} per "
                            f"{item.unit}): probably misread", ("rate", "rate_unit")))
    elif r is not None and supplier.past_orders < buyer.min_history_orders_for_large:
        est = landed.total if landed is not None and landed.complete else r
        if est < TOO_GOOD * ref:
            hits.append(RuleHit("too_good_to_be_true", "hold",
                                f"a supplier with {supplier.past_orders} past orders quotes about "
                                f"{est:,.2f} per {item.unit}, far below the owner's reference "
                                f"{ref:,.2f}: confirm terms and let the owner decide",
                                ("gst_included", "freight", "advance_pct")))
    if advance_requested and line.advance_pct is None:
        hits.append(RuleHit("advance_unspecified", "ask",
                            "they ask for an advance without saying how much", ("advance_pct",)))
    if line.sku is None:
        hits.append(RuleHit("unmatched_item", "ask", f"cannot tell which item '{line.raw_item}' is",
                            ("item",)))
    if landed is not None and not landed.complete:
        hits.append(RuleHit("unknown_field", "ask", "needed to price: " + ", ".join(landed.missing),
                            tuple(landed.missing)))
    if line.delivery_date and line.delivery_date < today:  # a date before today passes "before need-by" silently
        hits.append(RuleHit("delivery_date_past", "ask",
                            f"delivery date {line.delivery_date} is before today ({today}): probably misread",
                            ("delivery_date",)))
    if line.valid_until and line.valid_until < today:
        hits.append(RuleHit("quote_expired", "ask", f"quote was valid until {line.valid_until}",
                            ("valid_until",)))
    elif (not line.valid_until and quote_date and quote_valid_days
          and (date.fromisoformat(today) - date.fromisoformat(quote_date)).days > quote_valid_days):
        hits.append(RuleHit("quote_expired", "ask",
                            f"quote from {quote_date} gave no validity date and is older than "
                            f"{quote_valid_days} days", ("valid_until",)))
    if line.advance_pct is not None and line.advance_pct > buyer.max_advance_pct:
        hits.append(RuleHit("max_advance", "hold",
                            f"advance {line.advance_pct:g}% exceeds the owner's "
                            f"{buyer.max_advance_pct:g}% maximum"))
    if r is not None or (landed is not None and landed.complete):
        unit_price = (landed.total if landed is not None and landed.complete
                      else r * (1 + item.gst_rate))  # incomplete: rate plus GST as a floor on size
        order_value = unit_price * qty_item_units
        if (order_value >= buyer.large_order_rupees
                and supplier.past_orders < buyer.min_history_orders_for_large):
            hits.append(RuleHit("min_history_large_order", "hold",
                                f"order of about Rs {order_value:,.0f} is large and this supplier "
                                f"has {supplier.past_orders} past orders "
                                f"(minimum {buyer.min_history_orders_for_large})"))
    if landed is not None and landed.complete and landed.total > limits.walk_away:
        hits.append(RuleHit("above_walk_away", "note",
                            f"landed Rs {landed.total:,.2f} is above walk-away "
                            f"Rs {limits.walk_away:,.2f}"))
    if need_by and line.delivery_date and line.delivery_date > need_by:
        hits.append(RuleHit("need_by", "hold",
                            f"delivery {line.delivery_date} is after need-by {need_by}"))
    return hits
