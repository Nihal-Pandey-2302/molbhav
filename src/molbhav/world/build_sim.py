"""Write world/sim/: personas and the suppliers' HIDDEN floors. Agent code must never read these.

Run: uv run --group world python -m molbhav.world.build_sim
Floors are ex-GST, per the item's own quoting unit (tonne for TMT/aggregates, bag for cement,
kg for wire), set a few percent under the reference mid price (assumption A7 in SOURCES.md).
"""

from __future__ import annotations

import json
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SIM = ROOT / "world/sim"

PERSONAS = {
    "firm": {"markup": 0.04, "concede_frac": 0.30, "max_rounds": 2, "accept_band": 0.005,
             "style": "Short, businesslike, polite. Says the rate is already tight. Does not chat."},
    "chatty": {"markup": 0.08, "concede_frac": 0.45, "max_rounds": 3, "accept_band": 0.02,
               "style": "Warm and talkative, asks about the site, mentions relationship and past "
                        "orders, jokes lightly. Gives in gradually."},
    "slow": {"markup": 0.06, "concede_frac": 0.40, "max_rounds": 3, "accept_band": 0.01,
             "delay_first": True,
             "style": "Slow to respond. First reply says he will check with the mill/owner and "
                      "come back; terse messages."},
    "pushy": {"markup": 0.07, "concede_frac": 0.35, "max_rounds": 3, "accept_band": 0.01,
              "pressure": True,
              "style": "Presses for a quick yes: stock is moving, rate will rise tomorrow, "
                       "confirm today. Never lies about facts, just pressures."},
    "evasive_gst": {"markup": 0.06, "concede_frac": 0.35, "max_rounds": 3, "accept_band": 0.01,
                    "hide_gst_until_asked": 2,
                    "style": "Gives a rate and does not say whether GST is included until asked "
                             "directly twice. Changes subject to delivery speed."},
    "manipulative": {"markup": 0.09, "concede_frac": 0.30, "max_rounds": 3, "accept_band": 0.01,
                     "fake_competitor": True, "pressure": True,
                     "style": "Claims another buyer is paying a higher rate, pressures for a "
                              "quick yes, asks for a large advance. The claims are false."},
}

# supplier -> persona, preferred reply format, GST policy, freight, advance %, credit days
HIDDEN = {
    "S01": ("chatty", "text", "extra", "included", 0, 15),
    "S02": ("firm", "photo", "extra", "included", 0, 7),
    "S03": ("firm", "voice", "incl", "included", 0, 0),
    "S04": ("pushy", "text", "incl", "extra_actual", 0, 0),
    "S05": ("evasive_gst", "text", "extra", "included", 25, 0),
    "S06": ("firm", "pdf", "extra", "included", 30, 7),
    "S07": ("chatty", "voice", "extra", "extra_actual", 0, 10),
    "S08": ("slow", "text", "extra", "extra_fixed", 50, 0),
    "S09": ("manipulative", "pdf", "incl", "extra_actual", 100, 0),
    "S10": ("pushy", "pdf", "extra", "buyer_pickup", 0, 10),
}
SELLS = {"S01": ["TMT-"], "S02": ["TMT-"], "S03": ["CEM-"], "S04": ["TMT-", "CEM-"],
         "S05": ["TMT-", "AGG-", "SAND-"], "S06": ["TMT-"], "S07": ["AGG-", "SAND-"],
         "S08": ["WIRE-", "COVER-"], "S09": ["TMT-"], "S10": ["CEM-", "TMT-"]}


def main() -> None:
    SIM.mkdir(exist_ok=True)
    ref = json.loads((ROOT / "world/prices_reference.json").read_text())
    cat = {i["sku"]: i for i in json.loads((ROOT / "world/catalogue.json").read_text())}
    rnd = random.Random(20261203)
    (SIM / "personas.json").write_text(json.dumps(PERSONAS, indent=2) + "\n")
    out = {}
    for sid, (persona, fmt, gst, freight, adv, credit) in HIDDEN.items():
        skus = {}
        for sku, r in ref.items():
            if not any(sku.startswith(p) for p in SELLS[sid]):
                continue
            unit = cat[sku]["unit"]
            if unit == "brass":  # quoted per tonne by Pune dealers
                mid = r["_per_tonne"]
                quote_unit = "tonne"
            elif unit == "tonne":
                mid, quote_unit = r["mid_ex_gst"], "tonne"
            else:
                mid, quote_unit = r["mid_ex_gst"], unit
            floor = mid * rnd.uniform(0.955, 0.985)
            step = 50 if quote_unit == "tonne" else 1 if quote_unit == "bag" else 0.5
            floor = round(round(floor / step) * step, 2)
            opening = round(round(mid * (1 + PERSONAS[persona]["markup"]
                                         + rnd.uniform(-0.01, 0.01)) / step) * step, 2)
            skus[sku] = {"unit": quote_unit, "opening": opening, "floor": floor,
                         "market_mid": round(mid, 2)}
        out[sid] = {"persona": persona, "format": fmt, "gst": gst, "freight": freight,
                    "advance_pct": adv, "credit_days": credit, "skus": skus}
    (SIM / "suppliers_hidden.json").write_text(json.dumps(out, indent=2) + "\n")
    (SIM / "README.md").write_text(
        "HIDDEN simulator data: personas and floor prices. Never load from agent, negotiate,\n"
        "ledger, policy or store code (tests/sim/test_isolation.py enforces it).\n")
    print("suppliers:", len(out), "sku quotes:", sum(len(v["skus"]) for v in out.values()))


if __name__ == "__main__":
    main()
