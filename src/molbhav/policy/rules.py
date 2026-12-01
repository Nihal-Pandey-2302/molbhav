"""Owner rules (A4). Each rule has an id; every hold or ask names the rules that fired."""

from __future__ import annotations

from dataclasses import dataclass

from molbhav.contracts import Buyer, Item, LandedCost, Limits, QuoteLine, Supplier

RULE_IDS = (
    "unknown_field", "unmatched_item", "max_advance", "min_history_large_order",
    "quote_expired", "need_by", "above_walk_away",
)


@dataclass
class RuleHit:
    id: str
    effect: str  # "ask" | "hold" | "note"
    text: str
    fields: tuple[str, ...] = ()


def evaluate(line: QuoteLine, landed: LandedCost | None, buyer: Buyer, item: Item, limits: Limits,
             supplier: Supplier, qty_item_units: float, need_by: str | None,
             today: str) -> list[RuleHit]:
    hits: list[RuleHit] = []
    if line.sku is None:
        hits.append(RuleHit("unmatched_item", "ask", f"cannot tell which item '{line.raw_item}' is",
                            ("item",)))
    if landed is not None and not landed.complete:
        hits.append(RuleHit("unknown_field", "ask", "needed to price: " + ", ".join(landed.missing),
                            tuple(landed.missing)))
    if line.valid_until and line.valid_until < today:
        hits.append(RuleHit("quote_expired", "ask", f"quote was valid until {line.valid_until}",
                            ("valid_until",)))
    if line.advance_pct is not None and line.advance_pct > buyer.max_advance_pct:
        hits.append(RuleHit("max_advance", "hold",
                            f"advance {line.advance_pct:g}% exceeds the owner's "
                            f"{buyer.max_advance_pct:g}% maximum"))
    if landed is not None and landed.complete:
        order_value = landed.total * qty_item_units
        if (order_value >= buyer.large_order_rupees
                and supplier.past_orders < buyer.min_history_orders_for_large):
            hits.append(RuleHit("min_history_large_order", "hold",
                                f"order of about Rs {order_value:,.0f} is large and this supplier "
                                f"has {supplier.past_orders} past orders "
                                f"(minimum {buyer.min_history_orders_for_large})"))
        if landed.total > limits.walk_away:
            hits.append(RuleHit("above_walk_away", "note",
                                f"landed Rs {landed.total:,.2f} is above walk-away "
                                f"Rs {limits.walk_away:,.2f}"))
    if need_by and line.delivery_date and line.delivery_date > need_by:
        hits.append(RuleHit("need_by", "hold",
                            f"delivery {line.delivery_date} is after need-by {need_by}"))
    return hits
