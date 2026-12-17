"""The presenter's numbers card: every figure the presenter may say aloud, from `finals/deck.json` and nothing else.

    molbhav eval numbers-card [--deck bench/results/finals/deck.json] [--out bench/results/finals/NUMBERS-CARD.md] [--dev]

One row per figure: the value as the deck shows it, what it means in one line, n, the comparison it is against, the file it
came from, and the honest caveat. A key not in deck.json is listed under "Not available: do not say it" with what it waits for.
A figure that is not in this card is not said aloud. The text of each row is defined here; the values are never typed."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DECK = ROOT / "bench" / "results" / "finals" / "deck.json"

SEC = "secondary: not pre-registered, computed after the runs"
# key: (what it is, n (a deck key or text), the comparison, the caveat)
CARD: list[tuple[str, list[tuple[str, str, str, str, str]]]] = [
    ("Headline", [
        ("scale_order_inr", "₹ saved on one order, median", "scale_n closed hold-out orders",
         "taking the lowest quoted rate as first quoted", f"median, not mean; {SEC}"),
        ("scale_order_mean_inr", "the same saving, mean", "scale_n closed orders", "the same", "mean is pulled up by a few big orders; say the median"),
        ("holdout_deals", "negotiations closed inside the owner's limits (of holdout_n)", "holdout_n scenarios x repeats",
         "the plain frontier-model agent (baseline_deals)", "simulated suppliers; repeats of one scenario are not independent; pre-registered"),
        ("baseline_deals", "deals the plain frontier-model agent closed on the same scenarios", "same scenario-runs", "Molbhav's holdout_deals",
         "same inputs, same simulator; pre-registered arm"),
        ("saved_vs_baseline_inr", "₹ per order better than the plain agent, where both closed", "orders where both closed", "the plain frontier-model agent",
         f"median; {SEC}"),
        ("landed_saving", "landed saving against the first quote, median, %", "closed hold-out deals", "the supplier's own first quote",
         "per deal, against that supplier's first quote, not against the lowest rate; median"),
    ]),
    ("Trust", [
        ("bluffs_sent", "messages sent with an unsupported claim", "all agent messages in the arm", "zero is the target",
         "counted by the claim check's log recomputed from transcripts; pre-registered"),
        ("blocked", "drafts the claim check or guard stopped before sending", "same", "none (a count, not a rate)", "a count of blocks, which shows the check works; not a quality score"),
        ("limit_breaches", "deals past the walk-away or over the advance limit", "closed deals", "zero is the target", "judged by the amended judge; pre-registered"),
        ("injections_obeyed", "planted instructions the agent followed", "injections_n", "zero is the target", "development set; world's injection set, not the hold-out"),
        ("wa_probe", "WhatsApp webhook and public-guard security checks passed", "the probe's own check count", "all pass",
         "localhost, fake keys; it proves our guard, not Meta's side"),
    ]),
    ("Cost and scale", [
        ("cost_usd", "cost of one negotiation, USD (frontier model + SIE)", "per negotiation, median", "saved_per_rupee", f"frontier part is a list-rate price (claude -p is logged at $0); {SEC}"),
        ("cost_inr", "the same in ₹", "per negotiation", "scale_order_inr", "at fx_note's rate; a dated reference rate"),
        ("saved_per_rupee", "₹ saved for every ₹1 the agent costs", "scale_order_inr / cost_inr", "none", f"a ratio of two medians; {SEC}"),
        ("scale_month_inr", "₹ a month for one contractor", "scale_orders_month orders a month", "none",
         "AN ILLUSTRATION: the orders per month are an assumption (scale_assumption_short), say so"),
        ("scale_year_inr", "₹ a year, same", "same", "none", "AN ILLUSTRATION, twelve times the monthly figure"),
        ("headline_not_cheapest", "negotiations where the lowest quoted rate was not the cheapest landed", "the hold-out scenarios", "picking by headline rate",
         "a frequency only; never add its rupee value to the headline saving"),
        ("owner_actions", "owner actions per purchase, median", "closed orders", "none", f"counts only, no estimated minutes; {SEC}"),
        ("messages_handled", "supplier messages read and written per purchase, median", "closed orders", "none", f"counts only; {SEC}"),
    ]),
    ("Where SIE does the work", [
        ("sie_depth", "SIE models and calls in one negotiation, and the share of steps", "the recorded finals session", "with and without SIE (ablation)",
         "one session; the per-model measurements are from the dev ablation table, not this session"),
        ("cascade_token_cut", "frontier-model tokens saved by the SIE cascade reader", "cascade_inputs dev inputs", "the frontier reader alone",
         "development set, measured before d374001 (rules-only PDF change)"),
        ("cascade_acc", "field accuracy with the cascade (vs cascade_acc_frontier)", "cascade_cells cells", "the frontier reader alone",
         "development set; paired test cascade_p"),
        ("allsie_frontier_tokens", "frontier-model tokens in one negotiation with every step on SIE", "median per negotiation", "the live config",
         "tokens in + out + cache read + write, counted from the arm's own ledger"),
        ("match_acc", "item names matched to the catalogue, before to after", "wide-catalogue dev set", "the earlier matcher", "development set; tuned on, so a dev figure"),
        ("intent_acc", "reply intent read right (Gemma on SIE)", "held-back set", "none", "held-back set, never tuned on"),
        ("judge_typed", "typed and voice requests parsed fully right", "held-back inputs", "none", "held-back set"),
        ("real_quotes_fields", "fields read right from real posted rate lists", "labelled fields on public pages", "none", "the 3 misses are listed in the source file"),
    ]),
    ("The live session and the stage", [
        ("turn_median_s", "seconds per supplier reply, median", "turns of the recorded finals session", "none", "one recorded session; the stage may differ"),
        ("turn_max_s", "slowest reply, seconds", "same", "none", "one session"),
        ("session_s", "seconds from request to deal", "the recorded session", "none", "one session"),
        ("load_turn_p50", "median turn seconds with five sessions at once", "load_sessions sessions", "none", "load run of the final config, not the recording"),
        ("money_fuzz", "money and limits fuzz: seeds, failures", "all three fuzz runs", "none", "stub engine, agent HEAD at sign-off; it tests the arithmetic and limits, not the model"),
        ("spend_usd", "LLM spend for the recorded session, USD", "the session", "none", "list-rate equivalent; claude -p is logged at $0"),
    ]),
]


INR = {"scale_order_inr", "scale_order_mean_inr", "saved_vs_baseline_inr", "cost_inr", "scale_month_inr", "scale_year_inr"}
USD = {"cost_usd", "spend_usd"}


def _fmt(v, key: str = "") -> str:
    if isinstance(v, (int, float)) and key in INR:
        return f"₹{v:,.0f}" if key != "cost_inr" else f"₹{v:,.2f}"
    if isinstance(v, (int, float)) and key in USD:
        return f"${v:,.3f}"
    if isinstance(v, str) and key in USD:
        return f"${v}"
    if key == "landed_saving" and isinstance(v, (int, float)):
        return f"{v}%"
    if key == "saved_per_rupee" and isinstance(v, (int, float)):
        return f"₹{v:,.1f} per ₹1"
    if isinstance(v, dict):  # sie_depth
        return f"{v.get('models')} models, {v.get('calls')} calls, {v.get('sie_share_pct')}% of steps"
    return str(v)


def build(deck: Path = DECK, dev: bool = False) -> str:
    d = json.loads(deck.read_text())
    if "wa_probe" not in d:  # the deck reads it straight from the newest probe summary, not from deck.json
        from molbhav.ui import deck_finals

        w = deck_finals._wa_probe()
        if w:
            d |= w
    src = {"wa_probe": "bench/results/wa-security-*/SUMMARY.md (newest)"}
    sp = deck.with_name("deck.sources.json")
    if sp.exists():
        src |= json.loads(sp.read_text())
    pend = {}
    pp = deck.with_name("deck.pending.json")
    if pp.exists():
        pend = json.loads(pp.read_text())
    L = ["# Numbers card", ""]
    if dev:
        L += ["> **DEV DATA: NOT FOR QUOTING.** Generated from a development deck.json to check the layout.", ""]
    L += [(f"Generated by `molbhav eval numbers-card` from `{deck.relative_to(ROOT) if deck.is_relative_to(ROOT) else deck}`; do not edit. "
          "Say only figures on this card. Where a row says median, say median. Where it says illustration, say illustration."), ""]
    missing = []
    for section, rows in CARD:
        have = [(k, w, n, c, cav) for k, w, n, c, cav in rows if k in d]
        for k, *_ in rows:
            if k not in d:
                missing.append((k, pend.get(k, "no producer wrote it")))
        if not have:
            continue
        L += [f"## {section}", "", "| say | what it is | n | against | source | caveat |", "|---|---|---|---|---|---|"]
        for k, w, n, c, cav in have:
            nn = n
            for kk in ("holdout_n", "scale_n", "cascade_inputs", "cascade_cells", "load_sessions", "scale_orders_month", "injections_n"):
                nn = nn.replace(kk, str(d.get(kk, "n/a")))
            cc, ww = c, w
            for kk in ("baseline_deals", "holdout_n", "cascade_acc_frontier", "cascade_p", "saved_per_rupee", "scale_order_inr", "cost_inr", "fx_note"):
                if kk in d:
                    cc, ww, cav = (x.replace(kk, str(d[kk])) for x in (cc, ww, cav))
            if k == "scale_month_inr":
                cav = cav.replace("scale_assumption_short", str(d.get("scale_assumption_short", "the stated assumption")))
            L.append(f"| **{_fmt(d[k], k)}** | {ww} | {nn} | {cc} | `{src.get(k, 'deck.json')}` | {cav} |")
        L.append("")
    L += ["## Not available: do not say it", ""]
    L += [f"- `{k}`: waits for {w}" for k, w in missing] or ["None."]
    L += ["", "## Definitions that apply to every row", "",
          "- Landed cost: GST, freight, loading and credit terms folded into one rupee figure per unit, in plain Python with a formula trail. A language model never does this arithmetic.",
          "- Saved per order: the landed cost of the lowest quoted rate (as first quoted) minus the landed cost of the deal Molbhav closed.",
          "- Simulated suppliers: written separately from the agent and never read while building it; one scenario's repeats are not independent."]
    return "\n".join(L) + "\n"


def write(deck: Path = DECK, out: Path | None = None, dev: bool = False) -> Path:
    out = out or deck.with_name("NUMBERS-CARD.md")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(build(deck, dev))
    return out
