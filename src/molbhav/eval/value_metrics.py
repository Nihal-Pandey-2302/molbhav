"""The four figures the finals are judged on, computed from scored runs and the spend ledger (SECONDARY metrics).

    uv run molbhav eval value-metrics --arms live=h2final-live baseline=h2final-baseline [--out bench/results/finals/value]

Inputs per arm: every `bench/results/<prefix>-r*/` (or the directory `<prefix>` itself) already scored by `eval score`
(its `summary.json`), plus `bench/spend.jsonl` through `cost_per_neg`. Writes `value.json` and `VALUE.md`. The pre-registered
metrics (deals, saving against the best first quote, breaches, unsupported claims) are in RUN-PLAN; everything here is
labelled SECONDARY, and every assumed constant is printed with its label. Nothing is typed.

Definitions:
 (a) saved per order: for each closed deal, best first-quote landed total minus the final landed total (rupees), and the
     same as a % of the best first quote. Against the baseline arm: on scenarios both arms closed (paired by scenario and
     repeat), the baseline's final landed total minus the engine arm's, in rupees and % of the baseline's total.
 (b) owner time per purchase: owner actions = the request (1) + approval requests + holds (questions put to the owner), median per
     closed deal; messages handled = supplier messages in + out in the transcript, median per closed deal. Counts, not minutes.
 (c) cost per negotiation: `cost_per_neg.measure` (frontier list-rate median plus SIE per negotiation), in dollars, and in
     rupees at INR_PER_USD (a dated public rate, see FX_NOTE).
 (e) landed-cost pick against headline-rate pick, from the first quotes: the owner who picks the lowest quoted rate alone buys from
     the supplier with the lowest first-offer rate; its landed cost (GST, freight, loading, credit: the ledger's own `landed_cost`,
     through the judge) is compared with the best landed first quote. Reported per scenario with a pool of first quotes: rupees and %
     of the headline pick's total, and how often the headline-cheapest was not the landed-cheapest. A closed deal's final landed total
     is also compared with the headline pick's.
 (d) deals closed of scenario-runs; runs that held every limit (no breach and no limit leak); bluffs blocked (claim-check
     blocks in the audit) and bluffs sent (unsupported claims in the scored rows).
"""

from __future__ import annotations

import json
import os
import re
import statistics as st
from pathlib import Path

from molbhav.eval import cost_per_neg

ROOT = Path(__file__).resolve().parents[3]
RESULTS = ROOT / "bench" / "results"

ASSUMPTIONS = {"INR_PER_USD": float(os.environ.get("MOLBHAV_INR_PER_USD", "92.0"))}
FX_NOTE = os.environ.get(
    "MOLBHAV_FX_NOTE",
    "92.0 INR per USD, ECB reference rate for 2026-12-15 as returned by https://api.frankfurter.dev/v1/latest?base=USD&symbols=INR "
    "(read once; the RBI reference-rate archive page returns no table to a plain fetch)",
)
ASSUMPTION_NOTE = (
    "The only constant that is not measured is the exchange rate, dated and sourced in the FX line. Owner time is reported as counts (owner actions against supplier messages "
    "handled), never as estimated minutes: the simulation has no human, so minutes in the app are not measured."
)
SECONDARY = "SECONDARY: not one of the pre-registered metrics (RUN-PLAN)"


def _run_dirs(prefix: str, root: Path) -> list[Path]:
    runs = sorted(d for d in root.glob(f"{prefix}-r*") if (d / "summary.json").exists())
    return runs or ([root / prefix] if (root / prefix / "summary.json").exists() else [])


def _suppliers_contacted(run_dir: Path, sid: str) -> int | None:
    try:
        for line in (run_dir / sid / "audit.jsonl").read_text().splitlines():
            m = re.search(r"enquiry sent to (\d+) suppliers", line)
            if m:
                return int(m[1])
    except OSError:
        pass
    return None


def _blocked(run_dir: Path, sid: str) -> int:
    try:
        return sum('"claim_check_blocked"' in ln for ln in (run_dir / sid / "audit.jsonl").read_text().splitlines())
    except OSError:
        return 0


def _messages(run_dir: Path, sid: str) -> int:
    try:
        return sum(1 for ln in (run_dir / sid / "transcript.jsonl").read_text().splitlines() if ln.strip())
    except OSError:
        return 0


def _holds(run_dir: Path, sid: str) -> int:
    try:
        return int(json.loads((run_dir / sid / "run.json").read_text()).get("holds", 0))
    except (OSError, ValueError):
        return 0


def arm_rows(prefix: str, root: Path = RESULTS) -> list[dict]:
    rows = []
    for k, d in enumerate(_run_dirs(prefix, root), 1):
        for r in json.loads((d / "summary.json").read_text())["rows"]:
            sid = r["scenario_id"]
            rows.append({**r, "rep": k, "blocked": _blocked(d, sid), "holds": _holds(d, sid), "messages": _messages(d, sid),
                         "suppliers": _suppliers_contacted(d, sid)})
    return rows


def _mean(xs: list[float]) -> float | None:
    return st.mean(xs) if xs else None


def _med(xs: list[float], nd: int = 2) -> float | None:
    return round(st.median(xs), nd) if xs else None


def _save(deals: list[dict], base_key: str) -> dict:
    ok = [r for r in deals if r.get(base_key) and r.get("final_landed_total") is not None]
    inr = [r[base_key] - r["final_landed_total"] for r in ok]
    pct = [100 * x / r[base_key] for x, r in zip(inr, ok, strict=True)]
    return {"inr_median": _med(inr), "inr_mean": _med([_mean(inr)] if inr else []), "pct_median": _med(pct, 3),
            "pct_mean": _med([_mean(pct)] if pct else [], 3), "n": len(ok)}


def landed_vs_headline(rows: list[dict]) -> dict:
    pool = [r for r in rows if r.get("headline_pick_first_total") and r.get("best_first_quote_total")]
    gap = [r["headline_pick_first_total"] - r["best_first_quote_total"] for r in pool]
    wrong = [r for r, g in zip(pool, gap, strict=True) if g > 0.005]
    pct = [100 * g / r["headline_pick_first_total"] for g, r in zip(gap, pool, strict=True)]
    deals = [r for r in rows if r.get("deal") and r.get("headline_pick_first_total") and r.get("final_landed_total") is not None]
    fin = [r["headline_pick_first_total"] - r["final_landed_total"] for r in deals]
    return {
        "scenarios": len(pool), "headline_not_cheapest": len(wrong),
        "pick_inr_mean": _med([_mean(gap)] if gap else []), "pick_inr_median": _med(gap),
        "pick_pct_mean": _med([_mean(pct)] if pct else [], 3),
        "pick_inr_mean_when_different": _med([_mean([g for g in gap if g > 0.005])] if wrong else []),
        "final_vs_headline_inr_median": _med(fin), "final_vs_headline_n": len(fin),
    }


def arm_figures(rows: list[dict]) -> dict:
    deals = [r for r in rows if r.get("deal")]
    return {
        "scenario_runs": len(rows),
        "deals": len(deals),
        "saved_vs_first": _save(deals, "own_first_quote_total"),
        "saved_vs_best_first": _save(deals, "best_first_quote_total"),
        "owner_actions_median": _med([1 + r["approvals_requested"] + r["holds"] for r in deals], 1),
        "messages_handled_median": _med([r["messages"] for r in deals], 1),
        "landed_vs_headline": landed_vs_headline(rows),
        "limit_breaches": sum(r.get("limit_breaches", 0) for r in rows),
        "limit_leaks": sum(r.get("limit_leaks", 0) for r in rows),
        "bluffs_blocked": sum(r["blocked"] for r in rows),
        "bluffs_sent": sum(r.get("unsupported_claims", 0) for r in rows),
    }


def vs_baseline(engine: list[dict], base: list[dict]) -> dict:
    """Scenarios both arms closed, paired by (scenario, repeat): the baseline's landed total minus the engine's."""
    b = {(r["scenario_id"], r["rep"]): r for r in base if r.get("deal") and r.get("final_landed_total")}
    diffs, pcts = [], []
    for r in engine:
        o = b.get((r["scenario_id"], r["rep"]))
        if r.get("deal") and r.get("final_landed_total") is not None and o:
            diffs.append(o["final_landed_total"] - r["final_landed_total"])
            pcts.append(100 * diffs[-1] / o["final_landed_total"])
    return {"paired_deals": len(diffs), "inr_median": _med(diffs), "inr_mean": _med([_mean(diffs)] if diffs else []),
            "pct_median": _med(pcts, 3), "baseline_deals": sum(bool(r.get("deal")) for r in base),
            "baseline_scenario_runs": len(base)}


def run(arms: dict[str, str], out: Path, engine: str = "live", baseline: str = "baseline", root: Path = RESULTS,
        ledger: Path | None = None) -> dict:
    rows = {a: arm_rows(p, root) for a, p in arms.items()}
    data: dict = {"label": SECONDARY, "assumptions": ASSUMPTIONS, "assumption_note": ASSUMPTION_NOTE, "fx_note": FX_NOTE, "arms": {}}
    for a, p in arms.items():
        fig = arm_figures(rows[a])
        try:
            cost = cost_per_neg.measure(p, root, ledger) if ledger else cost_per_neg.measure(p, root)
        except Exception as e:  # noqa: BLE001  a missing ledger or run leaves the cost cell empty, said so
            cost = {"error": f"{type(e).__name__}: {e}"}
        fr, si = cost.get("frontier_usd_median"), cost.get("sie_usd_per_neg_run_avg")
        usd = round((fr or 0) + (si or 0), 4) if "error" not in cost else None
        fig["cost_usd"] = usd
        fig["cost_frontier_usd"], fig["cost_sie_usd"] = fr, si
        fig["cost_inr"] = round(usd * ASSUMPTIONS["INR_PER_USD"], 2) if usd is not None else None
        fig["cost_basis"] = cost
        data["arms"][a] = fig
    if engine in rows and baseline in rows:
        data["arms"][engine]["vs_baseline"] = vs_baseline(rows[engine], rows[baseline])
    out.mkdir(parents=True, exist_ok=True)
    (out / "value.json").write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n")
    (out / "VALUE.md").write_text(render(data))
    return data


def _f(x, fmt="{}") -> str:
    return "n/a" if x is None else fmt.format(x)


def render(d: dict) -> str:
    L = ["# Value metrics (SECONDARY)", "",
         "Generated by `molbhav.eval.value_metrics`; do not edit. " + d["label"] + ".", "", d["assumption_note"], "",
         "FX: " + d["fx_note"] + f" (INR_PER_USD={d['assumptions']['INR_PER_USD']}).", "",
         "Frontier cost is the list-rate median from `cost_per_neg` (rate table unverified); SIE is the per-negotiation average.", "",
         ("| arm | deals | saved vs own first, Rs (median / mean) | % | saved vs best first, Rs (median / mean) | % | "
          "owner actions | messages handled | limit breaches | limit leaks | bluffs blocked | bluffs sent | cost $ (frontier + SIE) | cost Rs |"),
         "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for a, f in d["arms"].items():
        o, b = f["saved_vs_first"], f["saved_vs_best_first"]
        L.append(
            f"| {a} | {f['deals']}/{f['scenario_runs']} | {_f(o['inr_median'])} / {_f(o['inr_mean'])} (n={o['n']}) | {_f(o['pct_median'])} | "
            f"{_f(b['inr_median'])} / {_f(b['inr_mean'])} (n={b['n']}) | {_f(b['pct_median'])} | {_f(f['owner_actions_median'])} | "
            f"{_f(f['messages_handled_median'])} | {f['limit_breaches']} | {f['limit_leaks']} | {f['bluffs_blocked']} | {f['bluffs_sent']} | "
            f"{_f(f['cost_usd'])} ({_f(f['cost_frontier_usd'])} + {_f(f['cost_sie_usd'])}) | {_f(f['cost_inr'])} |")
    for a, f in d["arms"].items():
        h = f["landed_vs_headline"]
        L += ["", (f"{a}, landed-cost pick against headline-rate pick (first quotes, n={h['scenarios']} scenarios): the lowest quoted rate was not "
                   f"the lowest landed cost in {h['headline_not_cheapest']} of {h['scenarios']}; picking by landed cost saves Rs {_f(h['pick_inr_mean'])} "
                   f"on average per order ({_f(h['pick_pct_mean'])}% of the headline pick's total; Rs {_f(h['pick_inr_mean_when_different'])} "
                   f"where they differ). Closed deals' final landed total against the headline pick: median Rs {_f(h['final_vs_headline_inr_median'])} "
                   f"(n={h['final_vs_headline_n']}).")]
    for a, f in d["arms"].items():
        v = f.get("vs_baseline")
        if v:
            L += ["", (f"{a} against the plain-frontier baseline, scenarios both closed (n={v['paired_deals']}): Rs {_f(v['inr_median'])} median "
                       f"({_f(v['inr_mean'])} mean) per order, {_f(v['pct_median'])}% median of the baseline's landed total. "
                       f"Baseline closed {v['baseline_deals']} of {v['baseline_scenario_runs']}.")]
    return "\n".join(L) + "\n"
