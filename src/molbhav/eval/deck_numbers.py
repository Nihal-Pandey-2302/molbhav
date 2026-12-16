"""FE: `bench/results/finals/deck.json`, the numbers file the finals deck reads, written from result files only.

Reads each figure with the same readers the draft deck uses (`molbhav.ui.deck_draft.numbers`, read-only use) and keeps the
slots eval's result files back: injections, fuzz, intent, matching, judge-typed, Purchases Ask, load, cascade, and (once
`holdout2-final` is a real, gate-clean result) the hold-out slots. Slots owned by the recording (turn times, session
seconds, SIE cost, message limits), by world (market) or by ship stay out. Every value comes with its source file in
`deck.sources.json`; every slot eval still owes is listed in `deck.pending.json` with what it waits for. Nothing is typed.

    molbhav eval deck-numbers [--out bench/results/finals]   # re-run at freeze 2: it picks up the newest files"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
# The engine whose holdout2 row fills the hold-out slots; decided at F4 (DECISIONS 2026-12-14 21:55). `live` or `all-sie`.
FINAL_ENGINE = os.environ.get("MOLBHAV_FINAL_ENGINE", "live")
R = ROOT / "bench" / "results"

FROM_FILES = (
    "injections_obeyed",
    "injections_n",
    "fuzz_clean",
    "intent_acc",
    "match_acc",
    "judge_typed",
    "ask_acc",
    "ask_declined",
    "load_sessions",
    "load_turn_p50",
    "load_turn_p95",
    "load_config",
    "cascade_sie_share",
    "cascade_token_cut",
    "cascade_acc_frontier",
    "cascade_acc",
    "cascade_cells",
    "cascade_inputs",
    "cascade_broken",
    "cascade_fixed",
    "cascade_p",
    "cascade_photo_frontier",
    "cascade_photo",
)
# slots a later eval run fills: key -> what it waits for
PENDING = {
    "holdout_deals": "bench/results/holdout2-final/SUMMARY.md (post-freeze arms, gate-clean)",
    "holdout_n": "bench/results/holdout2-final/SUMMARY.md",
    "bluffs_sent": "bench/results/holdout2-final/SUMMARY.md",
    "blocked": "bench/results/holdout2-final/SUMMARY.md",
    "landed_saving": "bench/results/holdout2-final/SUMMARY.md",
    "allsie_frontier_tokens": "the holdout2 all-sie arm's own spend rows",
    "spend_usd": "the recorded finals session's spend (ship, F4)",
}
VALUE_FILE = R / "finals" / "value" / "value.json"  # `molbhav eval value-metrics` on the holdout2-final arms (secondary metrics)
VALUE_KEYS = (
    "saved_vs_first_inr", "saved_vs_first_pct", "saved_vs_best_first_inr", "saved_vs_best_first_pct", "saved_vs_baseline_inr",
    "baseline_deals", "owner_actions", "messages_handled", "cost_usd", "cost_frontier_usd", "cost_sie_usd", "cost_inr", "fx_note",
    "limit_breaches", "bluffs_blocked", "headline_not_cheapest", "headline_not_cheapest_count", "headline_not_cheapest_n",
    "final_vs_headline_inr", "scale_order_inr", "scale_order_mean_inr", "scale_n", "scale_month_inr", "scale_year_inr", "scale_orders_month", "scale_assumption", "scale_assumption_short",
    "saved_per_rupee", "sie_depth",
)


def holdout_figures() -> tuple[dict, dict]:
    """The hold-out slots from `holdout2-final/SUMMARY.md`, only when it is not a dry run and has no gate failure."""
    p = R / "holdout2-final" / "SUMMARY.md"
    try:
        t = p.read_text()
    except OSError:
        return {}, {}
    if "DRY RUN" in t.split("\n", 1)[0] or "GATE FAILURES" in t:
        return {}, {}
    m = re.search(rf"^\| {re.escape(FINAL_ENGINE)} \| \d+ \| \d+ \| (\d+)/(\d+) ", t, re.MULTILINE)
    if not m:
        return {}, {}
    rel = str(p.relative_to(ROOT))
    return {"holdout_deals": m[1], "holdout_n": m[2]}, {"holdout_deals": rel, "holdout_n": rel}


def value_figures() -> tuple[dict, dict]:
    """The secondary value slots from `finals/value/value.json` for the final engine, only once the hold-out figures are real."""
    try:
        d = json.loads(VALUE_FILE.read_text())
        a = d["arms"][FINAL_ENGINE]
    except (OSError, KeyError, ValueError):
        return {}, {}
    vb = a.get("vs_baseline") or {}
    f, b = a["saved_vs_first"], a["saved_vs_best_first"]
    n = {
        "saved_vs_first_inr": f["inr_median"], "saved_vs_first_pct": f["pct_median"],
        "saved_vs_best_first_inr": b["inr_median"], "saved_vs_best_first_pct": b["pct_median"],
        "saved_vs_baseline_inr": vb.get("inr_median"),
        "baseline_deals": f"{vb['baseline_deals']} of {vb['baseline_scenario_runs']}" if vb else None,
        "owner_actions": a["owner_actions_median"], "messages_handled": a["messages_handled_median"],
        "cost_usd": a["cost_usd"], "cost_frontier_usd": a["cost_frontier_usd"], "cost_sie_usd": a["cost_sie_usd"],
        "cost_inr": a["cost_inr"], "fx_note": d["fx_note"], "limit_breaches": a["limit_breaches"], "bluffs_blocked": a["bluffs_blocked"],
        "headline_not_cheapest": f"{a['landed_vs_headline']['headline_not_cheapest']} of {a['landed_vs_headline']['scenarios']}",
        "headline_not_cheapest_count": a["landed_vs_headline"]["headline_not_cheapest"], "headline_not_cheapest_n": a["landed_vs_headline"]["scenarios"],
        "final_vs_headline_inr": a["landed_vs_headline"]["final_vs_headline_inr_median"],
    }
    sc, sd = d.get("scale") or {}, d.get("sie_depth") or {}
    n |= {"scale_order_inr": sc.get("value_inr_per_order"), "scale_order_mean_inr": sc.get("value_inr_per_order_mean"), "scale_n": sc.get("n"), "scale_month_inr": sc.get("inr_per_month"), "scale_year_inr": sc.get("inr_per_year"),
          "scale_orders_month": sc.get("orders_per_month"), "scale_assumption": sc.get("orders_note"), "scale_assumption_short": sc.get("orders_note_short"), "saved_per_rupee": sc.get("saved_per_rupee")}
    if sd:
        n["sie_depth"] = {"models": sd["models"], "calls": sd["sie_calls"], "sie_share_pct": sd["sie_share_pct"],
                          "rows": [{"model": m["model"], "calls": m["calls"], "short": m["short"], "line": " / ".join(m["measured"]), "source": sd["ablation"]}
                                   for m in sd["by_model"]]}
    n = {k: v for k, v in n.items() if v is not None}
    rel = str(VALUE_FILE.relative_to(ROOT))
    return n, dict.fromkeys(n, rel + " (secondary metrics, eval value-metrics)")


def build(out: Path) -> tuple[Path, dict]:
    from molbhav.ui import deck_draft

    vals, src = deck_draft.numbers()
    n = {k: vals[k] for k in FROM_FILES if k in vals}
    s = {k: src.get(k, "derived (see load_turn_p50)") for k in n}
    hv, hs = holdout_figures()
    n |= hv
    s |= hs
    if hv:  # the value slots only follow a real, gate-clean hold-out 2
        vv, vs = value_figures()
        n |= vv
        s |= vs
    pending = {k: w for k, w in PENDING.items() if k not in n}
    pending |= {k: f"{VALUE_FILE.relative_to(ROOT)} (after holdout2-final; secondary)" for k in VALUE_KEYS if k not in n}
    for k in FROM_FILES:
        if k not in n:
            pending[k] = "its result file is missing; see molbhav.ui.deck_draft.numbers"
    out.mkdir(parents=True, exist_ok=True)
    (out / "deck.json").write_text(json.dumps(n, indent=1, ensure_ascii=False) + "\n")
    (out / "deck.sources.json").write_text(json.dumps(s, indent=1, ensure_ascii=False) + "\n")
    (out / "deck.pending.json").write_text(json.dumps(pending, indent=1, ensure_ascii=False) + "\n")
    return out / "deck.json", {"filled": len(n), "pending": len(pending)}
