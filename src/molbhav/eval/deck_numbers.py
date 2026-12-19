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
    "spend_usd": "bench/spend.jsonl rows whose run_id is the recorded finals session's folder name (MOLBHAV_FINAL_SESSION)",
}
OWN = set(FROM_FILES) | set(PENDING) | {"routes", "money_fuzz", "real_quotes_fields", "market_example", "market_spread", "session_s", "turn_median_s", "turn_max_s", "sie_cost_usd", "msg_limits", "spend_usd"}
VALUE_FILE = R / "finals" / "value" / "value.json"  # `molbhav eval value-metrics` on the holdout2-final arms (secondary metrics)
VALUE_KEYS = (
    "saved_vs_first_inr", "saved_vs_first_pct", "saved_vs_best_first_inr", "saved_vs_best_first_pct", "saved_vs_baseline_inr",
    "baseline_deals", "owner_actions", "messages_handled", "cost_usd", "cost_frontier_usd", "cost_sie_usd", "cost_inr", "fx_note",
    "limit_breaches", "bluffs_blocked", "headline_not_cheapest", "headline_not_cheapest_count", "headline_not_cheapest_n",
    "final_vs_headline_inr", "scale_order_inr", "scale_order_mean_inr", "scale_n", "scale_month_inr", "scale_year_inr", "scale_orders_month", "scale_pick_inr", "scale_pick_mean_inr", "scale_bargaining_inr", "scale_bargaining_mean_inr", "scale_assumption", "scale_assumption_short",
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
    if d.get("engine") != FINAL_ENGINE:  # scale and baseline figures follow value.json's engine: never mix arms
        raise SystemExit(f"deck-numbers: {VALUE_FILE} was built for engine {d.get('engine')!r}, MOLBHAV_FINAL_ENGINE is {FINAL_ENGINE!r}; "
                         f"rerun value-metrics with --engine {FINAL_ENGINE}")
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
    n |= {"bluffs_sent": a["bluffs_sent"], "blocked": a["bluffs_blocked"],
          "landed_saving": f"{f['pct_median']}%" if f.get("pct_median") is not None else None}
    al = (d.get("arms") or {}).get("all-sie") or {}
    n["allsie_frontier_tokens"] = f"{al['frontier_tokens_median']:,}" if al.get("frontier_tokens_median") is not None else None
    n |= {"scale_order_inr": sc.get("value_inr_per_order"), "scale_order_mean_inr": sc.get("value_inr_per_order_mean"), "scale_n": sc.get("n"), "scale_month_inr": sc.get("inr_per_month"), "scale_year_inr": sc.get("inr_per_year"),
          "scale_orders_month": sc.get("orders_per_month"),
          "scale_pick_inr": (sc.get("per_order") or {}).get("pick", {}).get("median"),
          "scale_pick_mean_inr": (sc.get("per_order") or {}).get("pick", {}).get("mean"),
          "scale_bargaining_inr": (sc.get("per_order") or {}).get("bargaining", {}).get("median"),
          "scale_bargaining_mean_inr": (sc.get("per_order") or {}).get("bargaining", {}).get("mean"), "scale_assumption": sc.get("orders_note"), "scale_assumption_short": sc.get("orders_note_short"), "saved_per_rupee": sc.get("saved_per_rupee")}
    if sd:
        n["sie_depth"] = {"models": sd["models"], "calls": sd["sie_calls"], "sie_share_pct": sd["sie_share_pct"],
                          "rows": [{"model": m["model"], "calls": m["calls"], "short": m["short"], "line": " / ".join(m["measured"]), "source": sd["ablation"]}
                                   for m in sd["by_model"]]}
    n = {k: v for k, v in n.items() if v is not None}
    rel = str(VALUE_FILE.relative_to(ROOT))
    return n, dict.fromkeys(n, rel + " (secondary metrics, eval value-metrics)")


FINAL_SESSION = os.environ.get("MOLBHAV_FINAL_SESSION")  # the recorded finals session folder (ship, F4)


def extra_figures() -> tuple[dict, dict]:
    """Slots read from files other roles wrote: the market example, the money fuzz, real rate lists, the recorded session."""
    from molbhav.ui import deck_draft

    n: dict = {}
    s: dict = {}
    if FINAL_SESSION:
        v, sr = deck_draft.numbers(session=Path(FINAL_SESSION))
        for k in ("session_s", "turn_median_s", "turn_max_s", "sie_cost_usd", "msg_limits"):
            if k in v:
                n[k], s[k] = v[k], sr[k]
        rid = Path(FINAL_SESSION).name
        lines: dict[str, int] = {}  # union of the bench ledger and the session's own: per distinct line, the larger count of the two
        for led in (ROOT / "bench" / "spend.jsonl", Path(FINAL_SESSION) / "spend.jsonl"):
            try:
                cnt: dict[str, int] = {}
                for x in led.read_text().splitlines():
                    if x.strip():
                        cnt[x] = cnt.get(x, 0) + 1
                lines |= {k: max(v, lines.get(k, 0)) for k, v in cnt.items()}
            except OSError:
                pass
        rows = [json.loads(x) for x, c in lines.items() for _ in range(c)]
        mine = [r["usd"] for r in rows if r.get("run_id") == rid and r.get("stream") == "llm"]
        n_front = sum(1 for r in rows if r.get("run_id") == rid and r.get("stream") == "llm" and not str(r.get("label")).startswith("sim:"))  # simulated suppliers are not the agent's calls
        try:
            from molbhav.sie.feed import row as _row
            u = [_row(r) for r in (json.loads(x) for x in (Path(FINAL_SESSION) / "sie_usage.jsonl").read_text().splitlines() if x.strip())
                 if r.get("model") != "frontier"]  # frontier escalations of the cascade are frontier calls, not SIE calls
        except (OSError, ValueError):
            u = []
        if u:
            by: dict[str, int] = {}
            for r in u:
                by[r["step"]] = by.get(r["step"], 0) + 1
            loc = sum(not r["serverless"] and not r["cached"] for r in u)
            sv = sum(r["serverless"] for r in u)
            steps = ", ".join(f"{k} {v}" for k, v in sorted(by.items(), key=lambda kv: -kv[1]))
            rem = sum(r["cached"] for r in u)
            n["routes"] = (f"SIE served {len(u)} calls ({loc} local, {sv} Serverless, {rem} remembered): {steps}. "
                           f"The frontier model made {n_front} calls (writing messages and reading unsure quotes).")
            s["routes"] = f"{FINAL_SESSION}/sie_usage.jsonl + bench/spend.jsonl (run_id {rid})"
        if mine:
            n["spend_usd"], s["spend_usd"] = f"{sum(mine):.2f}", f"bench/spend.jsonl and the session's spend.jsonl (run_id {rid})"
    v, sr = deck_draft.numbers(session=ROOT / "no-session")
    for k in ("market_example", "market_spread"):
        if k in v:
            n[k], s[k] = v[k], sr[k]
    rq = sorted(R.glob("real-quotes-*/SUMMARY.md"), reverse=True)
    for f in rq:
        m = re.search(r"Overall: (\d+) of (\d+) labelled fields correct", f.read_text())
        if m:
            n["real_quotes_fields"], s["real_quotes_fields"] = f"{m[1]} of {m[2]}", str(f.relative_to(ROOT))
            break
    for f in sorted((ROOT / "world" / "results").glob("fw40-*/README.md"), reverse=True):
        rows = re.findall(r"^\| (money_fuzz[\w]*) [^|]*\| (\d+) \| (\d+) \|", f.read_text(), re.MULTILINE)
        if rows:
            seeds = sum(int(r[1]) for r in rows)
            n["money_fuzz"], s["money_fuzz"] = f"{seeds:,} seeds in {len(rows)} runs, {sum(int(r[2]) for r in rows)} failures", str(f.relative_to(ROOT))
            break
    return n, s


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
        try:  # deal rates with their denominators, computed here and never typed
            va = json.loads(VALUE_FILE.read_text())["arms"]
            nscen = len([x for x in (R / "h2-final-baseline-r1").iterdir() if x.is_dir() and x.name.startswith("hy")])
            rate = lambda a: f"{va[a]['deals']} of {va[a]['scenario_runs']} ({100 * va[a]['deals'] / va[a]['scenario_runs']:.0f}%)"
            n["holdout_deals_rate"] = rate(FINAL_ENGINE)
            s["holdout_deals_rate"] = str(VALUE_FILE.relative_to(ROOT))
            if "baseline" in va:
                n["baseline_deals_rate"] = rate("baseline")
                reps = {a: va[a]["scenario_runs"] // nscen for a in (FINAL_ENGINE, "baseline")}
                n["repeats_note"] = (f"The baseline ran {reps['baseline']} repeats of the {nscen} scenarios; "
                                     f"the {FINAL_ENGINE} arm ran {reps[FINAL_ENGINE]}.")
                s |= {k: str(VALUE_FILE.relative_to(ROOT)) for k in ("baseline_deals_rate", "repeats_note")}
            if "live" in va and FINAL_ENGINE != "live":
                n["live_deals_rate"] = rate("live")
                s["live_deals_rate"] = str(VALUE_FILE.relative_to(ROOT))
        except (OSError, KeyError, ValueError, ZeroDivisionError):
            pass
        try:  # the live engine's own figures, named as such; the one-arm check above covers the headline slots only
            lv = json.loads(VALUE_FILE.read_text())["arms"]["live"]
            if FINAL_ENGINE != "live":
                rel = str(VALUE_FILE.relative_to(ROOT))
                n |= {"live_deals": f"{lv['deals']} of {lv['scenario_runs']}", "live_cost_inr": lv["cost_inr"],
                      "live_cost_usd": lv["cost_usd"], "live_saved_vs_first_pct": lv["saved_vs_first"]["pct_median"]}
                s |= {k: rel for k in ("live_deals", "live_cost_inr", "live_cost_usd", "live_saved_vs_first_pct")}
        except (OSError, KeyError, ValueError):
            pass
    jf = R / "judge-fix-2026-12-19.md"
    if hv and jf.exists():  # the disclosure travels with the hold-out figures, never hand-typed
        line = next((x for x in jf.read_text().splitlines() if x.startswith("Footnote: ")), None)
        if line:
            n["judge_fix_footnote"] = line[len("Footnote: "):]
            s["judge_fix_footnote"] = str(jf.relative_to(ROOT))
    bn = R / "breach-note-2026-12-19.md"
    if hv and bn.exists():  # only when every counted breach is one world confirmed as the freight fault
        txt = bn.read_text()
        cm = re.search(r"^Confirmed freight-fault breaches: (\d+)$", txt, re.MULTILINE)
        nm = re.search(r"^Breach note: (.+)$", txt, re.MULTILINE)
        if cm and nm and "limit_breaches" in n and str(n["limit_breaches"]) == cm[1]:
            nb = n["limit_breaches"]
            n["limit_breaches_note"] = nm[1].replace("{n}", str(nb)).replace("{N}", str(hv["holdout_n"]))
            s["limit_breaches_note"] = str(bn.relative_to(ROOT))
    ev, es = extra_figures()
    n |= ev
    s |= es
    old = out / "deck.json"  # keep what another role wrote by hand: eval's own keys are replaced, the rest stay
    if old.exists():
        try:
            keep = {k: v for k, v in json.loads(old.read_text()).items() if k not in n and k not in OWN and k not in VALUE_KEYS}
        except ValueError:
            keep = {}
        n |= keep
        s |= {k: "kept from the previous deck.json (not an eval figure)" for k in keep}
    if "holdout_deals" in n and "scale_n" in n and str(n["scale_n"]) != str(n["holdout_deals"]):
        raise SystemExit(f"deck-numbers: holdout_deals {n['holdout_deals']} (hold-out table) and scale_n {n['scale_n']} (value.json) "
                         "count different deals: the headline slots come from different arms")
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
