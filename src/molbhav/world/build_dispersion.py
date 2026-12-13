"""FW26: price dispersion for 12 mm Fe500D TMT and OPC 53 cement across public Maharashtra price pages.

Run: uv run python -m molbhav.world.build_dispersion   -> world/market/dispersion-2026-12.json (and prints SUMMARY)

Inputs: rows of world/market/price_points.json (Tata nexarc, InfraLens; read 2026-12-13) plus rows read on
2026-12-13 from todaypricerates, civiconcepts, dreamcivil and comaron (below, each with the page's own words).
Every robots.txt was fetched first; pages of sites that name Claude/Anthropic agents in robots.txt (civilinfo.net,
indiamart.com) were NOT used. Public pages only, no logins, no personal data (no seller names).
The numbers are the pages' own, rounded; min/median/max/spread are computed here. Nothing is normalised for GST: each
point carries the page's own GST statement ("ex", "not_stated", ...). A band's point is its midpoint.
"""

from __future__ import annotations

import json
import statistics as st
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
WINDOW = ("2026-11-29", "2026-12-13")  # the dated pages; two weeks, because the pages update at different times
PTS = ROOT / "world/market/price_points.json"
TODAY = "2026-12-13"
TP = "https://property.todaypricerates.com/construction-building-materials-rate-in-"

# rows read on 2026-12-13 (page text quoted); date = the page's own date text ("2026-12" when only the month is given)
EXTRA = [
    {"series": "tmt", "date": "2026-12", "place": "Pune", "low": 59000, "high": 64000, "gst": "not_stated", "unit": "tonne",
     "source": "todaypricerates Pune", "url": TP + "Pune", "quote": "TMT Fe 500D: ₹59,000 – ₹64,000 per metric ton", "page_date": "Last Updated: December 2026"},
    {"series": "tmt", "date": "2026-12", "place": "Nashik", "low": 60000, "high": 66000, "gst": "not_stated", "unit": "tonne",
     "source": "todaypricerates Nashik", "url": TP + "Nashik", "quote": "Fe 500D: ₹60,000 – ₹66,000 per metric ton", "page_date": "Last Updated: December 2026"},
    {"series": "cement_opc53", "date": "2026-12", "place": "Pune", "low": 380, "high": 430, "gst": "not_stated", "unit": "bag50kg",
     "source": "todaypricerates Pune", "url": TP + "Pune", "quote": "OPC 53 Grade Cement: ₹380 – ₹430 per 50 kg bag", "page_date": "Last Updated: December 2026"},
    {"series": "cement_any", "date": "2026-12", "place": "Pune", "low": 340, "high": 395, "gst": "not_stated", "unit": "bag50kg",
     "source": "todaypricerates Pune (table)", "url": TP + "Pune", "quote": "| Cement | Bag | ₹ 340 | ₹ 365 | ₹ 395 |", "page_date": "Last Updated: December 2026"},
    {"series": "cement_any", "date": "2026-12-07", "place": "Pune", "low": 350, "high": 400, "gst": "incl", "unit": "bag50kg",
     "source": "civiconcepts", "url": "https://civiconcepts.com/blog/cement-price-list-today-per-kg", "quote": "| Pune | ₹350–₹400 | ₹7.00–₹8.00 |", "page_date": "Last updated: 7 December 2026"},
    {"series": "cement_any", "date": "2026-12-13", "place": "Pune", "low": 390, "high": 410, "gst": "not_stated", "unit": "bag50kg",
     "source": "dreamcivil", "url": "https://dreamcivil.com/cement-price-in-india-today/", "quote": "| Pune | ₹390 – ₹410 /bag | ₹7.80 – ₹8.20 /kg |", "page_date": "Sunday, December 13, 2026"},
]
# rows seen but kept out of the statistics, and why
EXCLUDED = [
    {"source": "comaron TMT guide", "why": "undated ('as of March 2026'), Fe500 not Fe500D; Pune Fe500 Rs 60/kg"},
    {"source": "comaron UltraTech guide", "why": "undated; Pune OPC 53 Rs 350 per bag"},
    {"source": "todaypricerates Nagpur", "why": "the Pune and Nagpur tables are identical (template reuse); counted once, as Pune"},
    {"source": "civiconcepts OPC 53 grade row, dreamcivil UltraTech OPC 53 Rs 450", "why": "no city"},
    {"source": "InfraLens pages fetched live on 2026-12-13", "why": "HTTP 403 for automated fetch; the rows used are the 29 Nov 2026 reads already in price_points.json"},
    {"source": "civilinfo.net", "why": "robots.txt disallows ClaudeBot, anthropic-ai and Claude-Web: not read"},
    {"source": "indiamart.com listings (Pune sellers)", "why": "robots.txt names ClaudeBot (Disallow: /): not used. Two listing pages were read before that line was noticed; nothing from them is in this file"},
]
PRICE_IDS = {"tmt": ["P001", "P002", "P003", "P004", "P005", "P008", "P009", "P010", "P014"],
             "cement_opc53": ["P021", "P022"],
             "cement_any": ["P015", "P017", "P019"]}


def _stats(points: list[dict]) -> dict:
    mids = [p["mid"] for p in points]
    med = st.median(mids)
    lo, hi = min(mids), max(mids)
    return {"n_points": len(points), "n_sources": len({p["source"].split(" Pune")[0].split(" Mumbai")[0].split(" Nashik")[0] for p in points}),
            "min": lo, "median": med, "max": hi, "spread_pct_of_median": round(100 * (hi - lo) / med, 1),
            "envelope_low": min(p["low"] for p in points), "envelope_high": max(p["high"] for p in points)}


def build() -> dict:
    rows = {r["id"]: r for r in json.loads(PTS.read_text())["points"]}
    series: dict[str, list[dict]] = {k: [] for k in PRICE_IDS}
    for k, ids in PRICE_IDS.items():
        for i in ids:
            r = rows[i]
            series[k].append({"id": i, "date": r["date"], "place": r["place"], "item": r["item"], "low": r["low"],
                              "high": r["high"], "mid": r["mid"] if r.get("mid") else (r["low"] + r["high"]) / 2,
                              "gst": r["gst"], "unit": r["unit"] if k == "tmt" else "bag50kg", "source": r["source"], "url": r["url"],
                              "scope": r.get("scope"), "read": TODAY})
    for e in EXTRA:
        series[e["series"]].append({k: e[k] for k in ("date", "place", "low", "high", "gst", "unit", "source", "url", "quote", "page_date")}
                                   | {"mid": (e["low"] + e["high"]) / 2, "read": TODAY})
    for pts in series.values():
        for p in pts:
            assert p["date"][:7] >= WINDOW[0][:7] and p["date"] >= WINDOW[0][:7]
    exp = json.loads((ROOT / "world/sim/expected/stress-01-gst-trap.json").read_text())
    ex = {s: {"headline_rate": v["headline_rate_per_tonne_or_unit"], "landed_per_tonne": v["landed_per_owner_unit"],
              "gst_included": v["true_terms"]["gst_included"], "freight": v["true_terms"]["freight"],
              "freight_amount": v["true_terms"]["freight_amount"], "credit_days": v["true_terms"]["credit_days"]}
          for s, v in exp["suppliers"].items()}
    by_head = sorted(ex, key=lambda s: ex[s]["headline_rate"])
    by_land = sorted(ex, key=lambda s: ex[s]["landed_per_tonne"])
    out = {"built": TODAY, "window": WINDOW, "places": "Pune, Nashik, Mumbai (Maharashtra)",
           "basis_note": "no GST normalisation: each point keeps the page's own GST statement; Tata nexarc rows are ex-GST and ex-freight, "
                         "InfraLens and todaypricerates state no basis",
           "series": series, "excluded": EXCLUDED,
           "summary": {"tmt_12mm_fe500d_per_tonne": _stats(series["tmt"]),
                       "cement_opc53_per_50kg_bag": _stats(series["cement_opc53"]),
                       "cement_any_grade_pune_per_50kg_bag": _stats(series["cement_any"])},
           "landed_cost_example": {
               "what": "synthetic stress fixture stress-01-gst-trap, 3 tonne 12 mm Fe500D to Hadapsar, landed cost from molbhav.ledger",
               "source_file": "world/sim/expected/stress-01-gst-trap.json", "suppliers": ex,
               "ranking_by_headline_rate": by_head, "ranking_by_landed_cost": by_land,
               "headline_winner_differs_from_landed_winner": by_head[0] != by_land[0],
               "gap_headline_cheapest_vs_landed_cheapest_per_tonne": round(ex[by_head[0]]["landed_per_tonne"] - ex[by_land[0]]["landed_per_tonne"], 2)}}
    return out


def main() -> None:
    out = build()
    p = ROOT / "world/market/dispersion-2026-12.json"
    p.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
    print("SUMMARY (window", out["window"], ")")
    for k, v in out["summary"].items():
        print(f"  {k}: min {v['min']:,.0f}  median {v['median']:,.0f}  max {v['max']:,.0f}  spread {v['spread_pct_of_median']}% of median  "
              f"({v['n_points']} points, {v['n_sources']} sites)")
    e = out["landed_cost_example"]
    print("  landed example: headline order", e["ranking_by_headline_rate"], "landed order", e["ranking_by_landed_cost"])
    print("wrote", p)


if __name__ == "__main__":
    main()
