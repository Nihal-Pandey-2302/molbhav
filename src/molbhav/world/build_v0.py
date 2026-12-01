"""Build world/ v0: buyer, catalogue, suppliers, history. Deterministic (seed 20261202).

Run: uv run --group world python -m molbhav.world.build_v0
All names, GSTINs and phone numbers are synthetic. GSTINs are well-formed but fail the check
digit on purpose, so none can belong to a real firm.
"""

from __future__ import annotations

import json
import random
from datetime import date, timedelta
from pathlib import Path

from molbhav.contracts import Buyer, Supplier, to_json
from molbhav.world.catalogue_data import catalogue, limits, public

ROOT = Path(__file__).resolve().parents[3]
WORLD = ROOT / "world"
SEED = 20261202

SUPPLIERS = [  # id, name, lang, city, gstin, wants history orders (0 = stranger), sells
    ("S01", "Shree Ganesh Steel Traders", "hinglish", "Pune (Hadapsar)", "27AAXFS4417M1Z7", 12,
     ["TMT-"]),
    ("S02", "Jagdamba Iron & Steel", "mr", "Pimpri-Chinchwad", "27AAQPJ8821K1ZB", 8, ["TMT-"]),
    ("S03", "Patil Cement Agency", "mr", "Pune (Wanowrie)", "27ABCPP3390R1Z4", 11, ["CEM-"]),
    ("S04", "Sharma Building Materials", "hi", "Pune (Bhosari)", "27AFWPS6602D1ZN", 7,
     ["TMT-", "CEM-"]),
    ("S05", "Mahalaxmi Traders", "hinglish", "Pune (Katraj)", "27AAHFM1054L1Z2", 0, []),
    ("S06", "Bharat Steel Corporation", "en", "Mumbai (Vashi)", "27AAACB7716Q1ZX", 3, ["TMT-"]),
    ("S07", "Kale Aggregates & Sand", "mr", "Pune (Phursungi)", "27AEJPK2288G1Z9", 6,
     ["AGG-", "SAND-"]),
    ("S08", "Om Sai Hardware & Wire", "hinglish", "Pune (Hadapsar)", "27AAMFO9935B1ZC", 4,
     ["WIRE-", "COVER-"]),
    ("S09", "Verma Steel Link", "hi", "Pune (Chakan)", "27AAJPV4043H1Z6", 0, []),
    ("S10", "Raj Infra Supplies", "en", "Navi Mumbai (Turbhe)", "27ABEFR5509C1ZP", 0, []),
]
# months back -> multiplicative price drift for the 6-month history (assumption A4)
DRIFT = {6: 0.985, 5: 0.99, 4: 1.0, 3: 1.01, 2: 1.005, 1: 1.0, 0: 1.0}


def main() -> None:
    rnd = random.Random(SEED)
    cat = catalogue()
    by_sku = {i["sku"]: i for i in cat}
    WORLD.mkdir(exist_ok=True)

    (WORLD / "catalogue.json").write_text(
        json.dumps([public(i) for i in cat], indent=2, ensure_ascii=False) + "\n")
    ref = {i["sku"]: {"mid_ex_gst": i["_mid"], "unit": i["unit"], "source": i["_src"],
                      **{k: v for k, v in i.items() if k in ("_per_tonne", "_tonne_per_brass",
                                                              "_kg_per_rod")}} for i in cat}
    (WORLD / "prices_reference.json").write_text(json.dumps(ref, indent=2) + "\n")

    # ---------------------------------------------------------------- history
    today = date(2026, 12, 1)
    orders = []
    n = 0
    for sid, name, lang, city, gst, want, sells in SUPPLIERS:
        pool = [i for i in cat if any(i["sku"].startswith(p) for p in sells)]
        for _ in range(want):
            n += 1
            days = rnd.randint(8, 180)
            d = today - timedelta(days=days)
            months_back = days // 30
            it = rnd.choice(pool)
            if it["unit"] == "tonne":
                qty = rnd.choice([1.0, 1.5, 2.0, 2.5, 3.0, 4.0, 5.0])
            elif it["unit"] == "bag":
                qty = rnd.choice([100, 150, 200, 300, 400])
            elif it["unit"] == "kg":
                qty = rnd.choice([50, 100, 150, 200])
            elif it["unit"] == "brass":
                qty = rnd.choice([2, 3, 4, 5, 6])
            else:
                qty = rnd.choice([200, 500, 1000])
            noise = rnd.uniform(-0.025, 0.03)
            rate = round(it["_mid"] * DRIFT[min(months_back, 6)] * (1 + noise), 2)
            fpu = {"tonne": [0, 0, 600, 800, 1000, 1200], "bag": [0, 0, 2, 3], "brass": [0, 600, 900],
                   "kg": [0], "piece": [0]}[it["unit"]]
            freight = round(rnd.choice(fpu) * qty, 2)
            terms = rnd.choice(["15 days credit", "7 days credit", "30% advance, balance on delivery",
                                "payment on delivery", "10 days credit"])
            if sid in ("S06",):
                terms = "30% advance, balance on delivery"
            subtotal = round(rate * qty, 2)
            gst = round(subtotal * it["gst_rate"], 2)
            orders.append({
                "order_id": f"H{n:03d}", "date": d.isoformat(), "supplier_id": sid,
                "lines": [{"sku": it["sku"], "qty": qty, "unit": it["unit"], "rate_ex_gst": rate,
                           "gst_rate": it["gst_rate"]}],
                "subtotal_ex_gst": subtotal, "gst": gst, "freight": freight,
                "total": round(subtotal + gst + freight, 2), "payment_terms": terms,
                "delivered_on_time": rnd.random() < (0.93 if sid not in ("S06", "S08") else 0.7),
            })
    orders.sort(key=lambda o: o["date"])
    (WORLD / "history.json").write_text(json.dumps(orders, indent=2) + "\n")

    # ---------------------------------------------------------------- suppliers (from history)
    sups = []
    for sid, name, lang, city, gst, want, sells in SUPPLIERS:
        mine = [o for o in orders if o["supplier_id"] == sid]
        otr = round(sum(o["delivered_on_time"] for o in mine) / len(mine), 2) if mine else None
        s = Supplier(supplier_id=sid, name=name, lang=lang, city=city, gstin=gst,  # type: ignore[arg-type]
                     past_orders=len(mine), on_time_rate=otr)
        sups.append(json.loads(to_json(s)))
    (WORLD / "suppliers.json").write_text(json.dumps(sups, indent=2, ensure_ascii=False) + "\n")

    # ---------------------------------------------------------------- buyer
    lim = [limits(i) for i in cat]
    for l in lim:
        if l["sku"] in ("TMT-12-FE500D", "TMT-16-FE500D", "TMT-10-FE500D"):
            l["need_by"] = "2026-12-11"
    buyer = Buyer(
        name="Kulkarni Constructions (fictional)", city="Pune", langs=["mr", "hinglish"],
        site_address="Plot 14, Survey 52, Hadapsar Industrial Estate, Pune 411013",
        gstin="27AAFPK7305E1Z3", max_advance_pct=30.0, min_history_orders_for_large=2,
        large_order_rupees=200000.0, cost_of_money_pct_per_month=1.5, limits=lim)
    (WORLD / "buyer.json").write_text(to_json(buyer) + "\n")
    print(f"catalogue={len(cat)} suppliers={len(sups)} history={len(orders)} limits={len(lim)}")
    _ = by_sku


if __name__ == "__main__":
    main()
