"""₹ saved so far against the lowest quoted rate, for a live order.

Same definition as eval's scale total (`eval/value_metrics.split_per_scenario`, `eval/judge.headline_pick`): the supplier an
owner would pick by the lowest first headline rate alone, priced at that supplier's own first landed quote, minus the best
landed price on the table now. Plain Python, Decimal to the paisa, with a trail; no model touches a number here.
"""
from __future__ import annotations

from collections import Counter
from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")


def _d(x) -> Decimal:
    return Decimal(str(x))


def saved_so_far(quote_events: list[dict], qty) -> dict:
    """`quote_events`: the run's `quote` events in order (body: rate, rate_unit, landed_per_unit; supplier_id on the event).
    Quotes without a complete landed price are ignored. Returns a dict whose `saved_inr` is None until two things exist: a
    first quote with a rate and a landed price, and a best landed price now."""
    first: dict[str, tuple[Decimal, Decimal, str]] = {}   # supplier -> (first rate, first landed/unit, rate unit)
    latest: dict[str, Decimal] = {}                       # supplier -> current landed/unit
    for ev in quote_events:
        b, sid = ev.get("body") or {}, ev.get("supplier_id") or ""
        if not sid or b.get("landed_per_unit") is None:
            continue
        landed = _d(b["landed_per_unit"])
        latest[sid] = landed
        if sid not in first and b.get("rate") is not None:
            first[sid] = (_d(b["rate"]), landed, str(b.get("rate_unit") or ""))
    out = {"saved_inr": None, "lowest_rate_supplier": None, "lowest_rate_first_landed_per_unit": None,
           "best_landed_per_unit": None, "best_supplier": None, "qty": str(qty), "trail": []}
    if not first or not latest or not qty:
        return out
    unit = Counter(u for _, _, u in first.values()).most_common(1)[0][0]
    comparable = {s: v for s, v in first.items() if v[2] == unit}   # rates are only comparable in one unit
    pick = min(comparable, key=lambda s: (comparable[s][0], s))
    base = comparable[pick][1]
    best_s = min(latest, key=lambda s: (latest[s], s))
    best = latest[best_s]
    q = _d(qty)
    saved = ((base - best) * q).quantize(CENT, ROUND_HALF_UP)
    out |= {"saved_inr": str(saved), "lowest_rate_supplier": pick, "lowest_rate_first_landed_per_unit": str(base),
            "best_landed_per_unit": str(best), "best_supplier": best_s,
            "lowest_rate_first_rate": str(comparable[pick][0]), "lowest_rate_first_unit": unit}
    out["trail"] = [
        f"lowest first headline rate: {pick} at {comparable[pick][0]} per {unit}",
        f"{pick} first landed {base} per unit",
        f"best landed now: {best_s} at {best} per unit",
        f"({base} - {best}) x {q} = {saved}",
    ]
    return out
