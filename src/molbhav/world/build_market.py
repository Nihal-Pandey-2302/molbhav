"""Write world/market/price_points.json from the pages read on 2026-12-13. Run: uv run python -m molbhav.world.build_market

Every row: id, date (the page's own date or the statement's), place, item, sku, unit, low, mid, high, gst, scope,
kind (price | trend | forecast), source, url, read_in_full, converted_from, note. Nothing here is estimated by us except
the labelled x1000 per-kg conversions.
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
TN = "https://www.tatanexarc.com/steel/tmt-bars/tmt-bars-in-maharashtra"
IL = "https://infralens.in/prices"
N = []


def add(**k):
    k.setdefault("mid", None)
    k.setdefault("converted_from", None)
    k.setdefault("read_in_full", True)
    k.setdefault("note", "")
    k["id"] = f"P{len(N) + 1:03d}"
    N.append(k)


def kg(place, date, brand, lo, hi, url, src, scope="retail", note=""):  # TMT 12 mm Fe500D, per kg -> per tonne
    add(date=date, place=place, item=f"TMT 12 mm Fe500D, {brand}", sku="TMT-12-FE500D", unit="tonne", low=lo * 1000,
        high=hi * 1000, gst="ex", scope=scope, kind="price", source=src, url=url, converted_from=f"Rs {lo}-{hi} per kg x 1000", note=note)


# ---- Tata nexarc Pune, updated 3 Dec 2026 ("GST + freight additional" = ex-GST)
kg("Pune", "2026-12-03", "Tata Tiscon", 58, 62, f"{TN}/pune-price/", "Tata nexarc Pune TMT price page")
kg("Pune", "2026-12-03", "JSW Neosteel", 58, 62, f"{TN}/pune-price/", "Tata nexarc Pune TMT price page")
kg("Pune", "2026-12-03", "SAIL", 59, 62, f"{TN}/pune-price/", "Tata nexarc Pune TMT price page")
kg("Pune", "2026-12-03", "Jindal Panther", 55, 58, f"{TN}/pune-price/", "Tata nexarc Pune TMT price page",
   note="the page's 12 mm Jindal row is Fe 500/500D/550 per piece with a per-kg column; Fe500D shown")
add(date="2026-12-03", place="Pune", item="TMT, trade band (Jindal Panther value grades)", sku="TMT-12-FE500D", unit="tonne",
    low=54400, high=55500, gst="ex", scope="trade", kind="price", source="Tata nexarc Pune TMT price page", url=f"{TN}/pune-price/",
    note="page says GST + freight additional; not stated to be 12 mm only")
add(date="2026-12-03", place="Pune", item="TMT retail band, all brands and grades", sku="TMT-12-FE500D", unit="tonne", low=55000,
    high=64000, gst="ex", scope="retail", kind="price", source="Tata nexarc Pune TMT price page", url=f"{TN}/pune-price/",
    converted_from="Rs 55-64 per kg x 1000", note="all sizes and brands, not only 12 mm Fe500D")
add(date="2026-12-02", place="Pune", item="TMT secondary hub (Jalna) supplying Pune", sku="TMT-12-FE500D", unit="tonne", low=None, high=None,
    gst="ex", scope="trade", kind="trend", source="Tata nexarc Pune TMT price page", url=f"{TN}/pune-price/",
    note="page: the Jalna hub that supplies Pune is down a further Rs 500 per tonne between 5 Nov and 2 Dec 2026")
# ---- Tata nexarc Mumbai, updated 3 Dec 2026
kg("Mumbai", "2026-12-03", "Tata Tiscon", 60, 62, f"{TN}/mumbai-price/", "Tata nexarc Mumbai TMT price page")
kg("Mumbai", "2026-12-03", "JSW Neosteel", 61, 64, f"{TN}/mumbai-price/", "Tata nexarc Mumbai TMT price page")
add(date="2026-12-03", place="Mumbai", item="TMT, trade level", sku="TMT-12-FE500D", unit="tonne", low=57000, high=58500, gst="ex",
    scope="trade", kind="price", source="Tata nexarc Mumbai TMT price page", url=f"{TN}/mumbai-price/",
    note="page: 'As of December 2026, trade-level TMT rates in Mumbai have eased to roughly Rs 57,000 - Rs 58,500 per tonne'")
add(date="2026-11-27", place="Mumbai", item="TMT primary rebar ex-Mumbai", sku="TMT-12-FE500D", unit="tonne", low=62500, high=62500,
    mid=62500, gst="ex", scope="mill/primary", kind="price", source="Tata nexarc Mumbai TMT price page", url=f"{TN}/mumbai-price/",
    note="page: primary rebar fell to Rs 62,500/t ex-Mumbai by 27 November; the page does not reconcile it with the December trade level")
add(date="2026-11-30", place="Mumbai", item="TMT early-November mill-list hike", sku="TMT-12-FE500D", unit="tonne", low=None, high=None,
    gst="ex", scope="mill", kind="trend", source="Tata nexarc Mumbai TMT price page", url=f"{TN}/mumbai-price/",
    note="page: Mumbai boards gave back about Rs 1/kg because the early-November mill-list hike did not hold; secondary bars down Rs 1,900/t")
add(date="2026-12-03", place="Mumbai", item="TMT December mill-list change", sku="TMT-12-FE500D", unit="tonne", low=-2000, high=-1000,
    gst="ex", scope="mill", kind="forecast", source="BigMint expectation quoted by Tata nexarc", url=f"{TN}/mumbai-price/",
    note="expected list CUTS of Rs 1,000-2,000 per tonne in December (a forecast, not a price)")
# ---- InfraLens, 29 Nov 2026 (50-city aggregate; GST not stated; brand rows 'inferred from brand premium')
add(date="2026-11-29", place="Pune", item="TMT 12 mm Fe500D, dealer-to-retail", sku="TMT-12-FE500D", unit="tonne", low=61000, high=67000,
    mid=64000, gst="not_stated", scope="dealer-to-retail", kind="price", source="InfraLens Pune steel page", url=f"{IL}/steel/pune",
    converted_from="Rs 61-67 per kg x 1000")
for place, lo, mid, hi in (("Pune", 402, 424, 446), ("Mumbai", 408, 430, 452)):
    add(date="2026-11-29", place=place, item="UltraTech PPC, 50 kg bag", sku="CEM-ULTRATECH-PPC", unit="bag", low=lo, mid=mid, high=hi,
        gst="not_stated", scope="dealer-to-retail", kind="price", source=f"InfraLens {place} cement page",
        url=f"{IL}/cement/{place.lower()}", note="brand rows are 'inferred from brand premium' on the page, not observed")
for place, lo, mid, hi in (("Pune", 384, 408, 431), ("Mumbai", 389, 413, 436)):
    add(date="2026-11-29", place=place, item="ACC F2R (PPC), 50 kg bag", sku="CEM-ACC-PPC", unit="bag", low=lo, mid=mid, high=hi,
        gst="not_stated", scope="dealer-to-retail", kind="price", source=f"InfraLens {place} cement page",
        url=f"{IL}/cement/{place.lower()}", note="inferred from brand premium")
for place, lo, mid, hi in (("Pune", 379, 405, 431), ("Mumbai", 384, 410, 436)):
    add(date="2026-11-29", place=place, item="Ambuja Compocem (PPC), 50 kg bag", sku="CEM-AMBUJA-PPC", unit="bag", low=lo, mid=mid, high=hi,
        gst="not_stated", scope="dealer-to-retail", kind="price", source=f"InfraLens {place} cement page",
        url=f"{IL}/cement/{place.lower()}", note="inferred from brand premium")
for place, lo, mid, hi in (("Pune", 432, 455, 478), ("Mumbai", 437, 460, 483)):
    add(date="2026-11-29", place=place, item="UltraTech OPC 53, 50 kg bag", sku="CEM-ULTRATECH-OPC53", unit="bag", low=lo, mid=mid, high=hi,
        gst="not_stated", scope="dealer-to-retail", kind="price", source=f"InfraLens {place} cement page",
        url=f"{IL}/cement/{place.lower()}", note="inferred from brand premium")
# ---- earlier points seen only in search-result snippets (not re-read on the page): the series' earlier end
add(date="2026-05-22", place="Pune", item="UltraTech PPC, 50 kg bag", sku="CEM-ULTRATECH-PPC", unit="bag", low=402, mid=424, high=446,
    gst="not_stated", scope="dealer-to-retail", kind="price", source="InfraLens Pune cement page (22 May 2026 snapshot, snippet)",
    url=f"{IL}/cement/pune", read_in_full=False, note="from a search result; the page now shows 29 Nov 2026")
add(date="2026-05", place="Pune", item="TMT Fe500D 32 mm", sku=None, unit="tonne", low=56600, high=56600, mid=56600, gst="ex",
    scope="trade", kind="price", source="Tata nexarc Pune TMT price page (May 2026, snippet)", url=f"{TN}/pune-price/",
    read_in_full=False, note="32 mm, not 12 mm; from a search result")

(ROOT / "world/market").mkdir(exist_ok=True)
(ROOT / "world/market/price_points.json").write_text(json.dumps({
    "read": "2026-12-13", "places": ["Pune", "Mumbai"],
    "caveats": ["public aggregator and portal pages, rounded; some rows modelled by the site ('inferred from brand premium')",
                "Tata nexarc rates exclude GST and freight; InfraLens does not state its GST basis",
                "no archived earlier snapshots were available: the series is one month of dated statements plus two snippet points",
                "per-kg to per-tonne rows are x1000 conversions, labelled in converted_from"],
    "points": N}, indent=2, ensure_ascii=False) + "\n")
print(len(N), "points")
