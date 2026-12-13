"""Fair-price band check on world's wide history, leave-one-out (dev data; the perturbations are synthetic).

For every history line of an item that has at least 3 other purchases: build the band from the others and
check the true line (a false anomaly = an unneeded ask), then three perturbed copies: the per-kg rate stated as per
tonne (unit), the 5/6 digits swapped (when the number has one), and the rate x3 (outlier). Reports counts and
which kind each was called. Writes bench/results/band-<date>/{results.json,SUMMARY.md}.
Run: uv run python -m molbhav.match.band_eval
"""

from __future__ import annotations

import json
from collections import Counter
from datetime import date
from pathlib import Path

from molbhav.contracts import Item, QuoteLine, from_json
from molbhav.match.band import build_band, check_quote

W = Path("world/wide")
OUT = Path(f"bench/results/band-{date.today().isoformat()}")


def main() -> None:
    cat = {i["sku"]: from_json(Item, json.dumps(i)) for i in json.loads((W / "catalogue.json").read_text())}
    hist = json.loads((W / "history.json").read_text())
    res = {"true_lines": 0, "false_anomalies": 0, "unit": Counter(), "swap": Counter(), "x3": Counter(), "n_unit": 0, "n_swap": 0, "n_x3": 0}
    false = []
    for o in hist:
        for ln in o["lines"]:
            item = cat[ln["sku"]]
            others = [h for h in hist if h is not o]
            band = build_band(item, others)
            if band is None:
                continue
            rate, unit = float(ln["rate_ex_gst"]), ln.get("unit") or item.unit

            def q(r, u, _ln=ln):
                return QuoteLine("q", "S", "x", sku=_ln["sku"], rate=r, rate_unit=u, gst_included=False)

            res["true_lines"] += 1
            if check_quote(q(rate, unit), item, band):
                res["false_anomalies"] += 1
                false.append((o["order_id"], ln["sku"], rate))
            if "kg" in item.to_unit and item.unit != "kg":  # per-kg rate written as if per item unit
                res["n_unit"] += 1
                an = check_quote(q(round(rate * item.to_unit["kg"], 2), unit), item, band)
                res["unit"][an.kind if an else "missed"] += 1
            txt = f"{rate:.0f}"
            if "5" in txt or "6" in txt:
                res["n_swap"] += 1
                sw = txt.translate(str.maketrans("56", "65"))
                an = check_quote(q(float(sw), unit), item, band, written=sw)
                res["swap"][an.kind if an else "missed"] += 1
            res["n_x3"] += 1
            an = check_quote(q(rate * 3, unit), item, band)
            res["x3"][an.kind if an else "missed"] += 1
    out = {k: (dict(v) if isinstance(v, Counter) else v) for k, v in res.items()} | {"false_anomaly_lines": false}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "results.json").write_text(json.dumps(out, indent=1))
    (OUT / "SUMMARY.md").write_text("# Fair-price band, leave-one-out on the wide history (dev data, synthetic perturbations)\n\n```json\n" + json.dumps(out, indent=1) + "\n```\n")
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
