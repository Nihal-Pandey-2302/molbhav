"""FS47: precision of price_band asks against labelled truth, so eval can apply the same scorer to holdout2 mechanically.

Three parts, all plain Python, no SIE, no spend:
  score_asks(rows)       rows = [{"kind": <anomaly kind>, "warranted": bool}] (one per ask a run made, judged against the labelled truth:
                         warranted = the supplier's message really carried that misreading or slip); returns precision per kind and overall
                         with Wilson intervals (`eval.stats.wilson`). This is the function F3 calls on holdout2.
  labelled_lines(...)    the band applied to the labelled lines of a scenario set (`world/scenarios/*/labels.json`) against the history
                         of that world. A labelled line is what the supplier meant (the label carries the stated rate and unit), so every ask
                         the band makes on one is a false alarm: this gives the false-alarm rate on real-looking inputs. (The tag
                         `rate_per_kg_for_tonne_item` is a stated per-kg rate for a tonne item, not a slip: the band converts it.)
  synthetic(...)         world/wide leave-one-out: the true history lines (non-anomalies) and perturbed copies (unit, 5/6 swap, x3).
                         Reports false alarms per true line (the prevalence-free number) and, because the perturbed copies are three times as
                         common as in real traffic, precision only next to it.
`python -m molbhav.match.band_precision [--world DIR]` -> bench/results/band-precision-<date>/{results.json,SUMMARY.md}. Dev data by default."""

from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

from molbhav.contracts import Item, QuoteLine, from_json
from molbhav.eval.stats import wilson
from molbhav.match.band import build_band, check_quote


def _pct(k: int, n: int) -> dict:
    lo, hi = wilson(k, n) if n else (0.0, 1.0)
    return {"k": k, "n": n, "p": round(k / n, 3) if n else None, "ci95": [round(lo, 3), round(hi, 3)]}


def score_asks(rows: list[dict]) -> dict:
    """Precision per anomaly kind and overall: warranted asks / asks made."""
    by: dict[str, list[bool]] = defaultdict(list)
    for r in rows:
        by[r["kind"]].append(bool(r["warranted"]))
    out = {k: _pct(sum(v), len(v)) for k, v in sorted(by.items())}
    out["all"] = _pct(sum(sum(v) for v in by.values()), sum(len(v) for v in by.values()))
    return out


def labelled_lines(world: Path = Path("world")) -> dict:
    cat = {i["sku"]: from_json(Item, json.dumps(i)) for i in json.loads((world / "catalogue.json").read_text())}
    hist = json.loads((world / "history.json").read_text())
    rows, skipped = [], Counter()
    from molbhav.eval.extraction import load_labels

    for it in load_labels(world / "scenarios"):
        for ln in it.lines:
            item = cat.get(ln.get("sku") or "")
            if item is None or ln.get("rate") is None:
                skipped["no sku or rate"] += 1
                continue
            band = build_band(item, hist)
            if band is None:
                skipped["no band"] += 1
                continue
            q = QuoteLine("q", it.supplier_id or "S", ln.get("raw_item") or "x", sku=item.sku, rate=ln["rate"], rate_unit=ln.get("rate_unit"),
                          gst_included=ln.get("gst_included"), gst_rate=ln.get("gst_rate"))
            an = check_quote(q, item, band)
            rows.append({"input": it.input_id, "sku": item.sku, "truth_anomaly": False, "ask": an.kind if an else None})
    asks = [r for r in rows if r["ask"]]
    return {"lines_with_a_band": len(rows), "skipped": dict(skipped), "false_alarms": _pct(len(asks), len(rows)), "asks": asks}


def synthetic(wide: Path = Path("world/wide")) -> dict:
    cat = {i["sku"]: from_json(Item, json.dumps(i)) for i in json.loads((wide / "catalogue.json").read_text())}
    hist = json.loads((wide / "history.json").read_text())
    clean = false = 0
    asks: list[dict] = []
    for o in hist:
        for ln in o["lines"]:
            item = cat[ln["sku"]]
            band = build_band(item, [h for h in hist if h is not o])
            if band is None:
                continue
            rate, unit = float(ln["rate_ex_gst"]), ln.get("unit") or item.unit

            def q(r, u, _ln=ln):
                return QuoteLine("q", "S", "x", sku=_ln["sku"], rate=r, rate_unit=u, gst_included=False)

            clean += 1
            if check_quote(q(rate, unit), item, band):
                false += 1
                asks.append({"kind": "clean_line", "warranted": False})
            if "kg" in item.to_unit and item.unit != "kg":
                an = check_quote(q(round(rate * item.to_unit["kg"], 2), unit), item, band)
                if an:
                    asks.append({"kind": an.kind, "warranted": True})
            txt = f"{rate:.0f}"
            if "5" in txt or "6" in txt:
                sw = txt.translate(str.maketrans("56", "65"))
                an = check_quote(q(float(sw), unit), item, band, written=sw)
                if an:
                    asks.append({"kind": an.kind, "warranted": True})
            an = check_quote(q(rate * 3, unit), item, band)
            if an:
                asks.append({"kind": an.kind, "warranted": True})
    return {"clean_lines": clean, "false_alarms": _pct(false, clean), "precision_with_3x_prevalence": score_asks(asks)}


def main(argv: list[str]) -> None:
    world = Path(argv[argv.index("--world") + 1]) if "--world" in argv else Path("world")
    res = {"labelled": labelled_lines(world), "synthetic": synthetic(world / "wide")}
    d = Path(f"bench/results/band-precision-{date.today().isoformat()}")
    d.mkdir(parents=True, exist_ok=True)
    (d / "results.json").write_text(json.dumps(res, indent=1, ensure_ascii=False))
    lab = res["labelled"]
    print({k: v for k, v in lab.items() if k != "asks"})
    print(res["synthetic"])


if __name__ == "__main__":
    main(sys.argv[1:])
