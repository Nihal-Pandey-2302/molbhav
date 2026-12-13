"""Public price points (FW17): dated, cited TMT and cement prices for Pune and Mumbai, a reference for sie's
fair-price band. Data: world/market/price_points.json (built by build_market.py from pages read on 2026-12-13).

    from molbhav.world.market import points, reference_range
    points("TMT-12-FE500D", place="Pune")                # every dated point
    reference_range("TMT-12-FE500D", "Pune", gst="ex", scope="trade")   # (low, high, [point ids]), rupees per tonne ex-GST

These are public, rounded, aggregated numbers (some modelled by the site, "inferred from brand premium"), not
quotes. Per-kg steel prices are converted to per tonne (x1000) and say so (`converted_from`). Rows marked
`read_in_full: false` come from a search-result snippet that was not re-read on the page: they are listed for
the series but excluded from reference_range unless asked.
"""

from __future__ import annotations

import json
from pathlib import Path

PATH = Path(__file__).resolve().parents[3] / "world/market/price_points.json"


def points(sku: str | None = None, place: str | None = None) -> list[dict]:
    rows = json.loads(PATH.read_text())["points"]
    return [r for r in rows if (sku is None or r["sku"] == sku) and (place is None or r["place"] == place)]


def reference_range(sku: str, place: str, gst: str = "ex", include_unread: bool = False,
                    scope: str | None = None) -> tuple[float, float, list[str]]:
    """Widest low and high over the dated points for this item, place and GST basis ('ex' = excludes GST, 'not_stated')."""
    rows = [r for r in points(sku, place) if r["gst"] == gst and r["kind"] == "price" and (scope is None or r["scope"] == scope)
            and (include_unread or r["read_in_full"])]
    if not rows:
        raise LookupError(f"no {gst}-GST price points for {sku} in {place}")
    return min(r["low"] for r in rows), max(r["high"] for r in rows), [r["id"] for r in rows]
