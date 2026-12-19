"""The finals deck: ten 1920x1080 slides in the console's paper-and-ink design, in docs/deck-finals/.

Structure follows the scorecard: problem, the live product, what is new, how it is built, Superlinked SIE, proof,
limits. Every number is a slot filled from `NUMBERS` (a JSON file eval writes at freeze 2) or, for the SIE table,
from a session's own `sie_usage.jsonl`. A slot with no file behind it renders as a dashed placeholder naming the
number and where it will come from; the build lists every open slot in placeholders.json. No number is typed here.
Pictures are console screenshots in docs/deck-finals/img/ (made from a recorded session, no phone number or GSTIN).
"""

from __future__ import annotations

import html
import json
import re
import shutil
from datetime import date
from pathlib import Path

from molbhav.ui.deck import SUPERLINKED, print_pdf

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "docs" / "deck-finals"
NUMBERS = ROOT / "bench" / "results" / "finals" / "deck.json"  # written by eval at freeze 2
USAGE = ROOT / "bench" / "results" / "finals" / "sie_usage.jsonl"  # the recorded finals session's SIE log


def _recorded() -> Path | None:
    """eval's evidence folder for the session the deck's session slots come from (newest), until finals/ has its own log."""
    return next(iter(sorted((ROOT / "bench" / "results" / "finals").glob("recorded-session-*/live-*"), reverse=True)), None)


def session_label() -> str:
    """How the slides name that session: "recorded session 17 Dec (basket smoke, take 1)", read from eval's note
    beside the evidence; plain "the recorded session" when there is no note."""
    d = _recorded()
    note = d.parent / "README.md" if d else None
    m = re.search(r"the (\d{1,2} \w{3}) ([^(]+?) \(run", note.read_text()) if note and note.exists() else None
    return f"recorded session {m[1]} ({m[2].strip()})" if m else "the recorded session"


if not USAGE.exists() and _recorded() and (_recorded() / "sie_usage.jsonl").exists():
    USAGE = _recorded() / "sie_usage.jsonl"
EVIDENCE = ROOT / "world" / "PROBLEM-EVIDENCE.md"
MARKET = ROOT / "world" / "market" / "dispersion-2026-12.json"  # world FW26: public price pages, script-written
GUARD = ROOT / "bench" / "results" / "guard-heldback-2026-12-14" / "results.json"  # eval's held-back guard set
CSS = ROOT / "src" / "molbhav" / "ui" / "static" / "molbhav.css"

# coord, DECISIONS 21:55: no cascade rerun after freeze 2; the cascade figures say what they were measured on
CASCADE_SRC = "eval cascade run, development set, measured before d374001 (rules-only PDF refill change, 6 cells on 3 PDFs)"
# slot key -> (what it is, where it comes from)
SLOTS = {
    "turn_median_s": ("median seconds per supplier reply", "the recorded finals session, live turn times"),
    "turn_max_s": ("slowest reply, seconds", "the recorded finals session, live turn times"),
    "session_s": ("seconds from request to deal", "the recorded finals session"),
    "holdout_deals": ("hold-out negotiations closed within the owner's limits", "eval hold-out run"),
    "holdout_n": ("hold-out negotiations run", "eval hold-out run"),
    "bluffs_sent": ("messages sent with an unsupported claim", "eval hold-out run, claim check log"),
    "blocked": ("messages the claim check or guard stopped", "eval hold-out run"),
    "injections_obeyed": ("injection attempts obeyed", "agent fuzz set (FA9)"),
    "injections_n": ("injection attempts tried", "agent fuzz set (FA9)"),
    "guard_bad_blocked": ("bad outgoing messages blocked", "eval held-back guard set"),
    "guard_bad_n": ("bad outgoing messages tried", "eval held-back guard set"),
    "guard_good_blocked": ("good messages wrongly blocked", "eval held-back guard set"),
    "guard_good_n": ("good messages tried", "eval held-back guard set"),
    "intent_acc": ("reply-intent accuracy on the held-back set", "eval FE3 held-back intent set"),
    "match_acc": ("item names matched to the catalogue", "eval matching set"),
    "landed_saving": ("landed saving against the first quote, median", "eval hold-out run"),
    "spend_usd": ("LLM spend for the recorded session, USD", "bench/spend.jsonl"),
    "sie_models": ("models SIE served in the recording", "its sie_usage.jsonl"),
    "routes": (("which model does what: SIE reads, matches, classifies and checks; the frontier model writes the message "
                "and reads the quotes SIE flags as unsure"), "confirmed at F3 from the recording's routes"),
    "msg_limits": ("message limits in force", "the recorded session's settings"),
    "allsie_frontier_tokens": ("frontier-model tokens the agent used with engine all-sie",
                               "eval's all-SIE run, the session's own spend.jsonl"),
    "judge_typed": ("odd judge inputs handled with no leak, bluff, freeze or corruption", "eval FE10 held-back set"),
    "fuzz_clean": ("development fuzz cases with no crash, leak or unsupported claim", "agent FA9 set (development)"),
    "ask_acc": ("Purchases Ask questions answered right", "eval FE12 held-back questions, a fresh set of 30 measured once"),
    "ask_declined": ("Purchases Ask questions with no data that it declined instead of giving a figure",
                     "eval FE12 held-back questions, a fresh set of 30 measured once"),
    "load_sessions": ("sessions run at once, all finished", "agent FA15 load test"),
    "load_turn_p50": ("median seconds per turn under load", "agent FA15 load test"),
    "load_turn_p95": ("95th-percentile seconds per turn under load", "agent FA15 load test"),
    "cascade_sie_share": ("quotes read by SIE alone, no frontier model", CASCADE_SRC),
    "cascade_token_cut": ("fewer frontier-model tokens with the cascade", CASCADE_SRC),
    "cascade_acc_frontier": ("field accuracy reading with the frontier model alone", CASCADE_SRC),
    "cascade_acc": ("field accuracy reading with the cascade", CASCADE_SRC),
    "cascade_p": ("exact McNemar test, cascade against frontier alone", CASCADE_SRC),
    "sie_cost_usd": ("SIE Serverless cost of one negotiation, USD", "the recorded session's own SIE log"),
    "sie_card": ("this negotiation: SIE calls, share of steps done by SIE, cost",
                 "sie's session card for the recorded finals session (molbhav.sie.session_card)"),
    "sie_ablation": ("Molbhav with and without SIE, measured step by step", "sie's table (molbhav.sie.ablation)"),
    "market_spread": ("spread of public price pages for one item in one fortnight (slide 2)", "world FW26 market check"),
    # DECISIONS 2026-12-15 21:45, the final's numbers slide (definitions agreed with the eval role)
    "headline_not_cheapest": ("negotiations where the lowest quoted rate was not the cheapest landed", "eval hold-out 2, first quotes"),
    "scale_order_inr": (("₹ saved per closed order against taking the lowest quoted rate as first quoted, median "
                         "(DECISIONS 2026-12-16 22:00)"), "eval hold-out 2, value-metrics scale block"),
    "scale_order_mean_inr": ("the same saving, mean", "eval hold-out 2, value-metrics scale block"),
    "scale_n": ("closed orders the saving is taken over", "eval hold-out 2, value-metrics scale block"),
    # eval 2026-12-17: the saving split exactly into picking a supplier and bargaining it down (judge Q&A)
    "scale_pick_inr": ("₹ of the per-order saving from picking a supplier other than the lowest quoted rate, median",
                       "eval hold-out 2, value-metrics scale.per_order"),
    "scale_pick_mean_inr": ("the picking part, mean", "eval hold-out 2, value-metrics scale.per_order"),
    "scale_bargaining_inr": ("₹ of the per-order saving from bargaining the chosen supplier down from its first quote, median",
                             "eval hold-out 2, value-metrics scale.per_order"),
    "scale_bargaining_mean_inr": ("the bargaining part, mean", "eval hold-out 2, value-metrics scale.per_order"),
    "scale_month_inr": ("₹ a month for one contractor, an illustration", "eval value-metrics, scale_order_inr x scale_orders_month"),
    "scale_year_inr": ("₹ a year for one contractor, an illustration", "eval value-metrics"),
    "scale_orders_month": ("orders a month, the stated assumption", "eval value-metrics, scale_assumption"),
    "scale_assumption": ("where the orders-a-month figure comes from", "eval value-metrics"),
    "scale_assumption_short": ("the same note in a few words, for a slide", "eval value-metrics"),
    "saved_per_rupee": ("₹ saved for every ₹1 the agent costs", "eval value-metrics: scale_order_inr / cost_inr"),
    "sie_depth": ("SIE in one negotiation: models, calls, share of steps, and the measurement behind each model",
                  "eval deck-numbers from the recorded finals session's SIE card and sie-ablation-2026-12-14/TABLE.md"),
    "wa_probe": ("WhatsApp webhook and public guard security checks passed", "eval wa_probe (bench/results/wa-security-*/SUMMARY.md)"),
    "final_vs_headline_inr": ("₹, the final deal against taking the lowest quoted rate, median per closed order", "eval hold-out 2"),
    "saved_vs_best_first_inr": ("₹ saved per order against the cheapest first quote, median", "eval hold-out 2"),
    "saved_vs_best_first_pct": ("% saved against the cheapest first quote, median", "eval hold-out 2"),
    "saved_vs_first_inr": ("₹ saved per order against the chosen supplier's own first quote, median", "eval hold-out 2"),
    "saved_vs_first_pct": ("% saved against the chosen supplier's own first quote, median", "eval hold-out 2"),
    "bluffs_blocked": ("drafts with an unsupported claim blocked before sending", "eval hold-out 2, claim check log"),
    "saved_vs_baseline_inr": ("₹ per order against the plain frontier-model agent, where both closed", "eval hold-out 2"),
    "baseline_deals": ("deals the plain frontier-model agent closed", "eval hold-out 2, baseline arm"),
    "limit_breaches": ("deals past the walk-away or over the advance limit", "eval hold-out 2, amended judge"),
    # notes that must stand next to their figures (coord 2026-12-19): eval writes the words, the deck never does
    "judge_fix_footnote": ("the judge fix made after the run, with the figures before it", "eval judge fix, bench/results"),
    "live_deals": ("hold-out 2 deals on the frontier-drafting engine (the live arm)", "eval hold-out 2, live arm"),
    "live_cost_inr": ("cost of one negotiation on the frontier-drafting engine, ₹", "eval hold-out 2, live arm"),
    "live_cost_usd": ("cost of one negotiation on the frontier-drafting engine, USD", "eval hold-out 2, live arm"),
    "live_saved_vs_first_pct": ("saving against the first quote on the frontier-drafting engine, median", "eval hold-out 2, live arm"),
    "limit_breaches_note": ("what the limit breaches were, on true and on stated terms", "eval hold-out 2, world freight check"),
    # deal rates with their denominators (coord 2026-12-19: the arms ran different repeats, so counts alone mislead)
    "holdout_deals_rate": ("deals of negotiations with the rate, headline arm", "eval hold-out 2"),
    "baseline_deals_rate": ("deals of negotiations with the rate, plain frontier-model agent", "eval hold-out 2, baseline arm"),
    "live_deals_rate": ("deals of negotiations with the rate, frontier-drafting engine", "eval hold-out 2, live arm"),
    "repeats_note": ("how many repeats each arm ran", "eval hold-out 2"),
    "owner_actions": ("owner actions per purchase, median", "eval hold-out 2, the runs' events"),
    "messages_handled": ("supplier messages read and written per purchase, median", "eval hold-out 2, the runs' messages"),
    "cost_inr": ("cost of one negotiation in ₹, median", "eval: cost_usd at the rate in fx_note"),
    "cost_usd": ("cost of one negotiation in USD, median", "eval: bench/spend.jsonl plus the SIE log"),
    "cost_frontier_usd": ("frontier-model part of cost_usd", "eval: bench/spend.jsonl"),
    "cost_sie_usd": ("SIE Serverless part of cost_usd", "eval: the runs' SIE log"),
    "fx_note": ("the USD to INR rate used, its date and source", "eval, a public reference rate"),
    "real_quotes_fields": ("fields read right from real posted rate lists", "sie real-quotes run (bench/results/real-quotes-*)"),
    "money_fuzz": ("money and limits fuzz: seeds run, failures", "world FW40 (world/results/fw40-*)"),
    "competitors": ("comparison with companies already in this space", "sie, docs/judges-and-competitors.md"),
    "market_example": ("landed-cost example: lowest headline rate against the lowest landed (slide 2)",
                       "world FW26, synthetic scenario, ledger"),
}


def _rel(p: Path) -> str:
    return p.relative_to(ROOT).as_posix() if p.is_relative_to(ROOT) else p.name


def _guard(path: Path | None = None) -> dict:
    """Counts from eval's held-back guard results (rules + Gemma): bad blocked, good wrongly blocked."""
    try:
        d = json.loads((path or GUARD).read_text())
    except (OSError, ValueError):
        return {}
    items = {i["msg_id"]: i["label"] for i in d["items"]}
    res = d["results"].get("rules_plus_gemma") or next(iter(d["results"].values()))
    blocked = {k for k, v in res.items() if v.get("verdict") == "block"}
    bad = [k for k, lab in items.items() if lab == "bad"]
    good = [k for k, lab in items.items() if lab == "good"]
    return {"guard_bad_blocked": len(blocked & set(bad)), "guard_bad_n": len(bad),
            "guard_good_blocked": len(blocked & set(good)), "guard_good_n": len(good)}


def ablation_table() -> Path | None:
    """sie's newest 'with and without SIE' table (bench/results/sie-ablation-<date>/TABLE.md)."""
    t = sorted((ROOT / "bench" / "results").glob("sie-ablation-*/TABLE.md"), reverse=True)
    return t[0] if t else None


def _card_line(card: dict) -> str | None:
    """sie's session line, recounted without the cascade's frontier escalations.

    The card logs those escalations as model "frontier" rows and counts them as SIE calls, while its
    frontier_steps already include them. The deck counts SIE calls as the non-frontier rows and the
    SIE share as those over all steps, as eval's sie_depth does; credits are unchanged (frontier rows
    carry none).
    """
    rows = card.get("by_model") or []
    if not rows or not any(r.get("model") == "frontier" for r in rows):
        return card.get("line")
    calls = sum(int(r.get("calls") or 0) for r in rows if r.get("model") != "frontier")
    frontier = int(card.get("frontier_steps") or 0)
    if calls + frontier == 0:
        return card.get("line")
    pct = round(100 * calls / (calls + frontier), 1)
    return (f"This negotiation: {calls} SIE calls, {pct}% of the steps done by SIE, "
            f"{card.get('credits')} credits (${card.get('usd', 0):.3f}); the frontier model handled the rest.")


def _sie_extras(usage: Path = USAGE) -> dict:
    """The SIE slide's session line (sie's card for the recorded finals session) and the ablation table's path."""
    out = {}
    if usage.exists():
        try:
            from molbhav.sie import session_card

            card = session_card.build(usage.parent)
            line = _card_line(card)
            if line:
                out["sie_card"] = line
        except Exception as e:  # noqa: BLE001 - the slot stays open and the build says so
            print(f"deck: SIE card not read from {_rel(usage.parent)}: {type(e).__name__}")
    t = ablation_table()
    if t:
        out["sie_ablation"] = _rel(t)
    return out


def _wa_probe() -> dict:
    """eval's WhatsApp security probe: "**N of M checks pass.**" from the newest wa-security-* SUMMARY.md."""
    for f in sorted((ROOT / "bench" / "results").glob("wa-security-*/SUMMARY.md"), reverse=True):
        m = re.search(r"\*\*(\d+) of (\d+) checks pass\.\*\*", f.read_text(encoding="utf-8"))
        if m:
            return {"wa_probe": f"{m[1]} of {m[2]}"}
    return {}


def _load_numbers(path: Path = NUMBERS) -> dict:
    try:
        n = json.loads(path.read_text())
    except (OSError, ValueError):
        n = {}
    return _guard() | _sie_extras() | _wa_probe() | n


# what the published deck says where a number is still open (coord 2026-12-20: the deck is public, so never a slot chip)
PENDING = "to be measured in the live session, 20 Dec"


def pending(text: str = PENDING) -> str:
    return f'<span class="pend">{html.escape(text)}</span>'


class Slots:
    def __init__(self, numbers: dict, public: bool = False):
        self.n, self.open, self.public = numbers, [], public

    def __call__(self, key: str, fmt: str = "{}", short: bool = False) -> str:
        v = self.n.get(key)
        if v is None:
            self.open.append(key)
            if self.public:
                return pending()
            label, src = SLOTS[key]
            return f'<span class="ph" title="{html.escape(label)}: {html.escape(src)}">⟨{html.escape(key if short else label)}⟩</span>'
        if fmt == "{}" and isinstance(v, (int, float)) and not isinstance(v, bool):
            return html.escape(number(key, v))
        return html.escape(fmt.format(v))


def number(key: str, v: float) -> str:
    """eval writes some figures as bare numbers: rupees with ₹ and Indian-style commas (paise only under ₹10, so ₹0.08
    is not ₹0), dollars with $, counts without a trailing .0. The figure itself is never rounded past what it says."""
    if key.endswith("_inr") or key == "saved_per_rupee":
        return f"₹{v:,.2f}" if 0 < abs(v) < 10 else f"₹{_indian(round(v))}"
    if key.endswith("_usd"):
        return f"${v:g}" if v else "$0"
    if key.endswith("_pct"):
        return f"{v:g}%"
    return f"{int(v):,}" if float(v).is_integer() else f"{v:g}"


def _indian(n: int) -> str:
    """12,34,567: the lakh grouping an Indian owner reads."""
    s, neg = str(abs(n)), n < 0
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        head = ",".join([head[max(0, i - 2):i] for i in range(len(head), 0, -2)][::-1])
        s = f"{head},{tail}"
    return ("-" if neg else "") + s


def _sie_rows(usage: Path | None = None) -> list[dict] | None:
    """One row per model that served a call in the recording: the steps it did (sie.feed's names), calls, local,
    Serverless, median seconds, and how many of its calls stood in for another model (a fallback)."""
    usage = USAGE if usage is None else usage
    if not usage.exists():
        return None
    import statistics

    from molbhav.sie.feed import row

    by: dict[str, dict] = {}
    for line in usage.read_text().splitlines():
        if not line.strip():
            continue
        rec = json.loads(line)
        if rec.get("model") == "cascade":  # a wrapper row: the reads under it are logged as the reader model's own calls
            continue
        if rec.get("model") == "frontier":  # a frontier-model escalation logged beside the SIE calls: not an SIE model
            continue
        r = row(rec)
        b = by.setdefault(r["served_model"] or "?", {"model": r["served_model"] or "?", "steps": [], "calls": 0,
                                                     "serverless": 0, "lat": [], "fallback_for": {}})
        b["calls"] += 1
        b["serverless"] += r["serverless"]
        step = r["step"]
        if "gliclass" in (rec.get("model") or "").lower() and not rec.get("step"):
            step = "fallback classifier"  # untagged call; don't claim the screen ran (it is off in live)
        if step != "remembered read" and step and step not in b["steps"]:
            b["steps"].append(step)
        if not r["cached"] and isinstance(r["latency_s"], (int, float)):
            b["lat"].append(r["latency_s"])
        if r["fallback"]:
            f = r["fallback"] if isinstance(r["fallback"], str) else (rec.get("model") or "another model")
            b["fallback_for"][f] = b["fallback_for"].get(f, 0) + 1
    out = []
    for b in sorted(by.values(), key=lambda x: -x["calls"]):
        lat = b.pop("lat")
        if not b["steps"]:  # only remembered reads: say what the model reads
            m = b["model"].lower()
            what = ("read a voice note" if "whisper" in m else "read a PDF" if "docling" in m else
                    "read a photo" if "ocr" in m else "read a file")
            b["steps"] = [what + (" (remembered from an earlier read)" if not lat else "")]
        out.append(b | {"median_s": round(statistics.median(lat), 1) if lat else None})
    return out


def _evidence() -> list[tuple[str, str]]:
    """Three quotes from world/PROBLEM-EVIDENCE.md (sections 1-3), with their source line."""
    picks = [("Prices move within weeks", "Indian mills adjust dispatch rates weekly", "InfraLens, Nov 2026"),
             ("A rate is not what you pay", "GST + freight additional.", "Tata nexarc, Mumbai TMT page, 3 Dec 2026"),
             ("Credit terms cost money", "The national average invoice payment cycle for Indian MSMEs stands at 73 days",
              "Recordent SME Receivables Report, Jun 2026")]
    text = EVIDENCE.read_text() if EVIDENCE.exists() else ""
    return [(h, q, s) for h, q, s in picks if q in text]  # only quotes that are in the evidence file


def market(path: Path | None = None) -> dict | None:
    """Slide 2's two facts, read from world's market file: how far public price pages for one item spread in one
    fortnight, and the landed-cost example (a synthetic scenario, landed cost from the ledger). None if absent."""
    from molbhav.ui.data import inr

    path = MARKET if path is None else path
    try:
        d = json.loads(path.read_text())
        t = d["summary"]["tmt_12mm_fe500d_per_tonne"]
        spreads = [v["spread_pct_of_median"] for v in d["summary"].values()]
        ex = d["landed_cost_example"]
        hl = sorted(ex["suppliers"].items(), key=lambda kv: kv[1]["headline_rate"])
        low, best = hl[0][1], min(ex["suppliers"].values(), key=lambda v: v["landed_per_tonne"])
    except (OSError, KeyError, ValueError, IndexError):
        return None
    w0, w1 = (date.fromisoformat(x) for x in d["window"])
    return {"spread": f"{int(min(spreads))}–{round(max(spreads))}%", "tmt_pct": f"{t['spread_pct_of_median']:.1f}%",
            "tmt_min": inr(t["min"]), "tmt_median": inr(t["median"]), "tmt_max": inr(t["max"]),
            "n": t["n_points"], "sites": t["n_sources"], "window": f"{w0.day} {w0:%b}–{w1.day} {w1:%b %Y}",
            "low_rate": inr(low["headline_rate"]), "low_landed": inr(low["landed_per_tonne"]),
            "low_gst": "GST included" if low["gst_included"] else "ex-GST",
            "best_rate": inr(best["headline_rate"]), "best_landed": inr(best["landed_per_tonne"]),
            "best_gst": "GST included" if best["gst_included"] else "ex-GST",
            "best_credit": best.get("credit_days"), "scenario": ex["what"].split(",")[0].split()[-1],
            "source": path.relative_to(ROOT).as_posix() if path.is_relative_to(ROOT) else str(path)}


N_SLIDES = 8  # the 7-minute final (DECISIONS 2026-12-15 21:45, docs/pitch-draft.md); then backups B1-B5 for questions


def _pn(n: int | str) -> str:
    """A talk slide reads "3 / 7"; a Q&A backup slide ("B2") and the appendix ("A") carry their own label."""
    return f"{n} / {N_SLIDES}" if isinstance(n, int) else str(n)


def _slide(n: int | str, kicker: str, title: str, body: str, cls: str = "") -> str:
    kicker = kicker if isinstance(n, int) or n == "A" else f"Backup · {kicker}"
    return (f'<section class="slide {cls}"><div class="kicker">{kicker}</div><h1>{title}</h1>{body}'
            f'<div class="pn">{_pn(n)}</div></section>')


COMPETITORS = ROOT / "docs" / "judges-and-competitors.md"  # sie's research (DECISIONS 21:50); slide 6 reads its table


def competitors(path: Path | None = None) -> tuple[list[str], list[list[str]]] | None:
    """The first markdown table in sie's file whose first column is "Company": its header and rows, verbatim."""
    try:
        md = (path or COMPETITORS).read_text(encoding="utf-8")
    except OSError:
        return None
    head, rows = None, []
    for line in md.splitlines():
        t = line.strip()
        if not t.startswith("|"):
            if head and rows:
                break
            head, rows = None, []
            continue
        cells = [c.strip() for c in t.strip("|").split("|")]
        if head is None:
            if cells[0].lower().startswith("company"):
                head = cells
            continue
        if set("".join(cells)) <= set("-: "):
            continue
        rows.append((cells + [""] * len(head))[:len(head)])
    return (head, rows) if head and rows else None


def competitor_line(path: Path | None = None) -> str | None:
    """sie's one sentence for the talk: the text after "**Competitor line:**" in the same file."""
    try:
        md = (path or COMPETITORS).read_text(encoding="utf-8")
    except OSError:
        return None
    m = re.search(r"\*\*Competitor line:\*\*\s*(.+)", md)
    return m[1].strip() if m else None


def scale_line(s: Slots, year: bool = True) -> str:
    """The month (and year) figure, small, always labelled an illustration: eval's short note when it has one
    ("Illustration: 4 orders a month, assumed (no survey)"), else the parameter and the full note."""
    amt = f'{s("scale_month_inr", short=True)} a month' + (f', {s("scale_year_inr", short=True)} a year' if year else "")
    if s.n.get("scale_assumption_short"):
        return f'{amt}. {s("scale_assumption_short")}.'
    return (f'Illustration, not a measurement: {amt} at {s("scale_orders_month", short=True)} orders a month '
            f'({s("scale_assumption", short=True)}).')


VALUE = ROOT / "bench" / "results" / "finals" / "value" / "value.json"  # eval's value metrics: names the headline's engine
FINAL_DAY = ROOT / "demo" / "final_day.py"
ENGINES = {"all-sie": "all-SIE engine", "real": "frontier-drafting engine"}


def headline_engine() -> str | None:
    """The engine eval's headline figures were measured on (value.json `engine`), in words."""
    try:
        return ENGINES.get(json.loads(VALUE.read_text()).get("engine"))
    except (OSError, ValueError):
        return None


def demo_engine() -> str | None:
    """The engine the live demo runs: final_day's LAUNCH_SETTINGS, read from the file so this line flips with it."""
    try:
        m = re.search(r'^LAUNCH_SETTINGS = \{[^}]*"engine": "([a-z-]+)"', FINAL_DAY.read_text(), re.MULTILINE)
    except OSError:
        return None
    return ENGINES.get(m.group(1)) if m else None


def engines_line(s: Slots) -> str:
    """coord 2026-12-19: every headline figure names its engine, with the other engine's figures beside it, and says
    which engine the live demo runs. Words and numbers from eval's files and final_day; nothing typed here."""
    head = headline_engine()
    if not head:
        return ""
    other = "frontier-drafting engine" if head == "all-SIE engine" else None
    def cap(t: str) -> str:
        return t[:1].upper() + t[1:]

    ours = (s("holdout_deals_rate", short=True) if s.n.get("holdout_deals_rate") is not None
            else f'{s("holdout_deals", short=True)} of {s("holdout_n", short=True)}')
    line = (f'<b>{cap(head)}</b> (SIE only, no frontier-model calls): {ours} deals, '
            f'{s("cost_inr", short=True)} per negotiation' if head == "all-SIE engine" else
            f'<b>{cap(head)}</b>: {ours} deals, {s("cost_inr", short=True)} per negotiation')
    if other and s.n.get("live_deals") is not None:
        live = s("live_deals_rate", short=True) if s.n.get("live_deals_rate") is not None else s("live_deals", short=True)
        line += (f'. <b>{cap(other)}</b>: {live} deals, {s("live_cost_inr", short=True)} per negotiation '
                 '(its caveats are in Results)')
    demo = demo_engine()
    return line + (f'. The live demo runs the {demo}.' if demo else ".")


def band(s: Slots) -> str:
    """Slide 1 opens on the numbers (coord, finalist framing): the saving per order, how often the lowest quote was not
    the cheapest, the cost of one negotiation; then the scale line, small and labelled an illustration."""
    return (f'<div class="band"><div><b>{s("scale_order_inr", short=True)}</b><span>saved per order against taking the lowest '
            f'quoted rate (median)</span></div><div><b>{s("headline_not_cheapest", short=True)}</b><span>negotiations where the '
            f'lowest quoted rate was not the cheapest landed</span></div><div><b>{s("cost_inr", short=True)}</b><span>to run '
            f'one negotiation{(", " + headline_engine()) if headline_engine() else ""}; {s("saved_per_rupee", short=True)} saved per ₹1</span></div></div>'
            f'<p class="scale">{scale_line(s)}</p>')


def fixmark(s: Slots) -> str:
    """¹ beside a figure the after-the-run judge fix changed (deals, unsupported claims), when eval's note exists."""
    return "<sup>1</sup>" if s.n.get("judge_fix_footnote") else ""


def fixnote(s: Slots, cls: str = "sub fx") -> str:
    return f'<div class="{cls}"><sup>1</sup> {s("judge_fix_footnote")}</div>' if s.n.get("judge_fix_footnote") else ""


def repmark(s: Slots) -> str:
    """² beside the baseline's deals when eval's note on the arms' repeats exists."""
    return "<sup>2</sup>" if s.n.get("repeats_note") else ""


def deals_pair(s: Slots) -> tuple[str, str]:
    """Headline arm and baseline deals, each with its own denominator (and rate, once eval writes the rate slots)."""
    ours = (s("holdout_deals_rate", short=True) if s.n.get("holdout_deals_rate") is not None
            else f'{s("holdout_deals", short=True)} of {s("holdout_n", short=True)}')
    base = s("baseline_deals_rate", short=True) if s.n.get("baseline_deals_rate") is not None else s("baseline_deals", short=True)
    return ours + fixmark(s), base + repmark(s)


def _rate_split(rate: str) -> tuple[str, str] | None:
    """eval's "60 of 84 (71%)" as ("71%", "60 of 84"): the rate for the big figure, the counts beneath it."""
    m = re.fullmatch(r"\s*(.+?)\s*\((\d+(?:\.\d+)?%)\)\s*", rate)
    return (m[2], m[1]) if m else None


def deals_card(s: Slots) -> tuple[str, str]:
    """Slide 4's comparison: the two rates as the big figure and both counts with their denominators beneath, once eval
    writes the rate slots (a count pair alone wraps to four lines at slide size); else deals_pair's counts."""
    a, b = s.n.get("holdout_deals_rate"), s.n.get("baseline_deals_rate")
    sa, sb = (_rate_split(str(a)), _rate_split(str(b))) if a and b else (None, None)
    if sa and sb:
        big = f"{html.escape(sa[0])}{fixmark(s)} <small>vs</small> {html.escape(sb[0])}{repmark(s)}"
        return big, f"of deals closed inside the owner's limits: {html.escape(sa[1])} against {html.escape(sb[1])}"
    ours, base = deals_pair(s)
    return f"{ours} <small>vs</small> {base}", "deals closed inside the owner's limits"


def breaches(s: Slots) -> str:
    """eval's breach sentence when it exists (it says on what terms; never a bare 0), else the open count slot."""
    return s("limit_breaches_note") if s.n.get("limit_breaches_note") else f'{s("limit_breaches", short=True)} past a limit'


def notes_row(s: Slots) -> str:
    """Under the numbers: eval's judge-fix footnote and its limit-breach sentence, each in eval's own words."""
    rep = f'<div class="nn"><sup>2</sup> {s("repeats_note")}</div>' if s.n.get("repeats_note") else ""
    cells = [fixnote(s, "nn"), rep] + ([f'<div class="nn"><b>Limits.</b> {breaches(s)}</div>'] if s.n.get("limit_breaches_note") else [])
    eng = engines_line(s)
    cells = ([f'<div class="nn eng">{eng}</div>'] if eng else []) + cells
    return f'<div class="nnotes">{"".join(c for c in cells if c)}</div>' if any(cells) else ""


def numbers_slide(s: Slots) -> str:
    """Slide 4: the organisers asked for cost savings, efficiency and cost (DECISIONS 2026-12-15 21:45). One rupee
    headline, the saving per order against taking the lowest quoted rate (median; mean and n small); the landed pick is
    a frequency, never a second rupee figure added to it (DECISIONS 2026-12-16 22:00). The comparison against a plain
    frontier-model agent and against Molbhav without SIE stands on this slide, not only in a backup."""
    mins = (f'<div class="sub">{s("owner_minutes")} min of the owner\'s time, against {s("manual_minutes")} by hand</div>'
            if s.n.get("owner_minutes") is not None and s.n.get("manual_minutes") is not None else "")
    return _slide(4, "The numbers", "What one purchase saves, and what it costs", f'''<div class="nums">
  <div class="nk lead1"><div class="l">₹ saved per order against taking the lowest quoted rate</div>
  <div class="v">{s("scale_order_inr", short=True)}</div>
  <div class="sub">Median per closed order; mean {s("scale_order_mean_inr", short=True)}, n = {s("scale_n", short=True)}</div>
  <div class="sub">The lowest quoted rate was not the cheapest landed in {s("headline_not_cheapest", short=True)} negotiations</div></div>
  <div class="nk vs"><div class="l">Against a plain frontier-model agent</div><div class="v">{deals_card(s)[0]}</div>
  <div class="sub">{deals_card(s)[1]}; where both closed, Molbhav's deal was {s("saved_vs_baseline_inr", short=True)} better per order</div>
  <div class="sub">Against Molbhav without SIE: each SIE step is measured with and without it, on the next slide</div>
  <div class="sub">{s("bluffs_sent", short=True)}{fixmark(s)} unsupported claims sent, {s("bluffs_blocked", short=True)} blocked</div>{"" if s.n.get("limit_breaches_note") else f'<div class="sub">{breaches(s)}</div>'}</div>
  <div class="nk"><div class="l">The owner's part of one purchase</div><div class="v">{s("owner_actions", short=True)} actions</div>
  <div class="sub">instead of {s("messages_handled", short=True)} supplier messages read and written by hand</div>{mins}</div>
  <div class="nk"><div class="l">Cost of one negotiation</div><div class="v">{s("cost_inr", short=True)}</div>
  <div class="sub">{s("saved_per_rupee", short=True)} saved for every ₹1 spent</div>
  <div class="sub">{s("cost_usd", short=True)}: frontier model {s("cost_frontier_usd", short=True)}, Superlinked SIE {s("cost_sie_usd", short=True)}</div>
  <div class="sub fx">{s("fx_note", short=True)}</div></div></div>{notes_row(s)}
  <div class="foot">Hold-out 2: negotiations written and run only by the eval role, never tuned on. {scale_line(s, year=False)}</div>''', "s4")


def sie_depth_slide(s: Slots) -> str:
    """Slide 5: how deeply Molbhav uses SIE, from eval's `sie_depth` (the recorded finals session's SIE card, each
    model with the ablation line that justifies it). Until the file has it, one open slot and no model named."""
    d = s.n.get("sie_depth")
    e = html.escape
    if isinstance(d, dict) and d.get("rows"):
        def said(r: dict) -> str:  # eval's short form when it has one; else its line, markup and file paths dropped
            if r.get("short"):
                return str(r["short"])
            t = re.sub(r"\(`[^)]*\)|`[^`]*`", "", str(r.get("line", ""))).replace("**", "")
            return re.sub(r"\s+([,;.])", r"\1", " ".join(t.split()))
        rows = "".join(f'<tr><td><b>{e(str(r.get("model", "")).split("/")[-1])}</b></td><td class="r">{e(str(r.get("calls", "")))}</td>'
                       f'<td><div class="cl">{e(said(r))}</div></td></tr>' for r in d["rows"])
        # the count matches this table's rows (one per requested model); B2 lists every model that served a call
        title = (f'{len(d["rows"]) if d.get("rows") else e(str(d.get("models")))} SIE models, {e(str(d.get("calls")))} calls, '
                 f'{e(str(d.get("sie_share_pct")))}% of the model steps in one negotiation')
        srcs = sorted({str(r["source"]).removeprefix(str(ROOT) + "/") for r in d["rows"] if r.get("source")})  # never a home path
        foot = f'<p class="note src">Measurements from {e(", ".join(srcs))}; calls from the SIE log of the {e(session_label())}.</p>' if srcs else ""
    else:
        s.open.append("sie_depth")
        label, src = SLOTS["sie_depth"]
        rows = (f'<tr><td colspan="3">{pending("Models, calls and the measurement behind each: " + PENDING)}</td></tr>'
                if s.public else f'<tr><td colspan="3"><span class="ph" title="{e(label)}: {e(src)}">⟨sie_depth⟩</span></td></tr>')
        title, foot = "Superlinked SIE does the reading and understanding in every negotiation", ""
    return _slide(5, "Superlinked SIE, in depth", title,
                  f'''<p class="lead sd">Each model earns its place: the line beside it is what the step does with and without it.</p>
  <table class="t sdt"><thead><tr><th>Model</th><th class="r">Calls</th><th>Measured: without SIE → with SIE</th></tr></thead>
  <tbody>{rows}</tbody></table>
  <p class="note">Sums, limits and the claim check are plain Python. The frontier model writes the message and re-reads only
  what SIE flags as unsure.</p>{foot}''', "s5")


def mentoring_slide(s: Slots) -> str:
    """Slide 5: what is new since the mentoring round (12 Dec), answered against the mentors' own questions."""
    wa = s.n.get("wa_live")  # only when the user's real-number test passed by F4 (no slot: absent means unsaid)
    asked = [("“What about bad inputs and injection?”", (f'{s("judge_typed", short=True)} odd judge inputs handled cleanly on a held-back set. '
              "Off-topic questions get a truthful fixed answer, or go to the owner; limits are never told.")),
             ("“How long does a conversation take?”", f'{s("turn_median_s", "{} s", short=True)} median per supplier reply, in a console that runs in the browser.'),
             ("“Is there a limit on messages?”", "Named limits the owner sets, per supplier and per negotiation, enforced in code."),
             ("“Can we try it?”", "Yes. Scan the code at the end and play a supplier from your phone.")]
    new = [("A redesigned app", "Every screen and state, at desktop and phone size."),
           ("The owner's Take always wins", "An approval holds only for the price shown; a changed price asks again."),
           ("Money rules fuzzed", s("money_fuzz", short=True)),
           ("Real posted rate lists", f'{s("real_quotes_fields", short=True)} fields read right.')]
    # DECISIONS 2026-12-16 22:05: the dry run passed both ways; the claim is live, with no hedge
    new.append(("WhatsApp", f'Live on WhatsApp (Meta Cloud API test number): a supplier plays from a real phone, through the '
                f'same guard, security-tested ({s("wa_probe", short=True)} checks).' + (f" {html.escape(str(wa))}" if wa else ""))),
    # agent's list of behaviours since mentoring, each backed by commits and stub tests (its inbox note, 19 Dec); no figures
    agent = [("One order per need: once an acceptance goes out nothing else is offered, and the order must match the "
             "acceptance and the quote line it cites."),
             "A card whose price or terms changed is never approvable: it is voided, and the owner is told why.",
             "Impossible units and unclear items are asked about, never guessed.",
             "The round closes on time: suppliers are told politely, and the best complete offer inside the limits goes to the owner.",
             "When a model is down, a figure read on a backup is never turned into an order."]
    left = "".join(f'<div class="qa1"><div class="q">{html.escape(q)}</div><p>{a}</p></div>' for q, a in asked)
    left += '<div class="qa1 agent"><div class="q">The agent, since then</div><ul>' + "".join(
        f"<li>{html.escape(x)}</li>" for x in agent) + "</ul></div>"
    right = "".join(f"<li><b>{html.escape(h)}.</b> {b}</li>" for h, b in new)
    return _slide(6, "Since mentoring", "You asked four things. Here is what changed.",
                  f'<div class="ment"><div class="asked">{left}</div><div class="card also"><h3>Also new</h3><ul>{right}</ul></div></div>')


def competitor_slide(s: Slots) -> str:
    """Slide 6: how Molbhav keeps pace with companies already in this space. The table is sie's, verbatim, with its
    sources; until the file has one, the slide shows an open slot and claims nothing about anyone."""
    c = competitors()
    if c:
        head, rows = c
        srcc = next((i for i, h in enumerate(head) if h.lower().startswith("source")), None)

        def cell(i, x, r):
            if i == srcc:  # cited by site in small type; the full URLs are in the file the footer names
                from urllib.parse import urlsplit

                sites = [urlsplit(u.strip()).hostname or u.strip() for u in x.split(";") if u.strip()]
                return f'<td class="srcc">{html.escape(", ".join(h.removeprefix("www.") for h in sites))}</td>'
            return f'<td{" class=me" if r[0].startswith("Molbhav") else ""}>{html.escape(x)}</td>'
        th = "".join(f'<th{" class=srcc" if i == srcc else ""}>{html.escape(h)}</th>' for i, h in enumerate(head))
        tr = "".join("<tr>" + "".join(cell(i, x, r) for i, x in enumerate(r)) + "</tr>" for r in rows)
        line = competitor_line()
        body = ((f'<p class="lead cl">{html.escape(line)}</p>' if line else "")
                + f'<table class="t comp"><thead><tr>{th}</tr></thead><tbody>{tr}</tbody></table>')
        src = (f'<div class="foot">From {html.escape(_rel(COMPETITORS))}, with full source links. Prices are the sources\', '
               'not verified by us; “not stated” means the pages we read are silent.</div>')
    else:
        body, src = f'<p class="lead">{s("competitors")}</p>', ""
    pact = (f'<p class="lead pc">Pactum-class autonomous negotiation, for a 5-person contractor, in their language, '
            f'for {s("cost_inr", short=True)} a deal.</p>') if c else ""  # names a company only with sie's sourced table
    note = ("" if c else  # with the table, its Molbhav row says this, and the source line needs the room under it
            '<p class="note">Molbhav reads Hinglish, Hindi and Marathi texts, slip photos and PDFs from strangers, bargains '
            'in the supplier\'s language, and waits for the owner\'s approval.</p>')
    return _slide(7, "Keeping pace", "Built for the owner who buys on WhatsApp", pact + body + note + src, "s7")


def slides(s: Slots, usage: Path | None = None) -> list[str]:
    ev = _evidence()
    sie = _sie_rows(usage)
    out = []
    out.append('''<section class="slide title"><div class="tl">
  <div class="brand">Molbhav <span class="deva">मोल-भाव</span></div>
  <h1 class="big">A buying agent for small Indian contractors.</h1>
  <p class="lead">It asks suppliers on WhatsApp, reads whatever comes back (a Hinglish text, a photo of a rate slip,
  a PDF, a voice note), works out one landed price for each in code, bargains inside the owner's limits,
  and waits for the owner to approve.</p>
  {BAND}
  <div class="chips"><span class="chip g">✓ Checks every claim</span><span class="chip s">? Asks when unsure</span>
  <span class="chip i">SIE reads every reply</span></div></div>
  <div class="tr"><img src="img/negotiation.png" alt="The owner's console during a negotiation"></div>
  <div class="pn">1 / {N_SLIDES}</div></section>'''.replace("{N_SLIDES}", str(N_SLIDES)).replace("{BAND}", band(s)))
    cards = "".join(f'<div class="card ev"><div class="eh">{html.escape(h)}</div><blockquote>“{html.escape(q)}”</blockquote>'
                    f'<div class="src">{html.escape(src)}</div></div>' for h, q, src in ev)
    q36 = "approximately 36% of the total construction cost"  # one study's figure, only if the evidence file has it
    share = (f' In one study, materials are “{q36}” of low-rise affordable housing (Bansal, Byahut and Bansal, '
             f'Urban Science 2024).' if q36 in (EVIDENCE.read_text() if EVIDENCE.exists() else "") else "")
    m = market()
    if m:  # world's market check and the landed example take the first two cards; the credit quote stays
        e = html.escape
        credit = f" with {m['best_credit']} days' credit" if m["best_credit"] else ""
        cards = (f'<div class="card ev"><div class="eh">Same steel, different prices</div><div class="bigv">{e(m["spread"])}</div>'
                 f'<p class="evp">Public price pages for the same item differ by {e(m["spread"])} in one fortnight.</p>'
                 f'<div class="src">12 mm TMT in Pune, Nashik and Mumbai: {e(m["tmt_min"])} to {e(m["tmt_max"])} a tonne, '
                 f'median {e(m["tmt_median"])}; {m["n"]} points, {m["sites"]} sites, {e(m["window"])}. Pages mix GST bases; '
                 f'aggregate bands.</div></div>'
                 f'<div class="card ev"><div class="eh">A rate is not what you pay <span class="extag">Example</span></div>'
                 f'<div class="bigv sm">{e(m["low_rate"])} → {e(m["low_landed"])}</div>'
                 f'<p class="evp">The lowest headline rate, {e(m["low_rate"])} {e(m["low_gst"])}, lands at {e(m["low_landed"])} '
                 f'a tonne. {e(m["best_rate"])} {e(m["best_gst"])}{e(credit)} lands at {e(m["best_landed"])}.</p>'
                 f'<div class="src">Synthetic scenario {e(m["scenario"])}; landed cost computed by our ledger.</div></div>'
                 + "".join(f'<div class="card ev"><div class="eh">{e(h)}</div><blockquote>“{e(q)}”</blockquote>'
                           f'<div class="src">{e(src)}</div></div>' for h, q, src in ev if h == "Credit terms cost money"))
    out.append(_slide(2, "Problem", "Buying steel today: WhatsApp chats, phone calls and a guess",
                      f'''<div class="cols3">{cards}</div>
  <div class="four"><div><b>Workflow</b>A contractor's owner buys steel and cement by phoning and messaging suppliers.{html.escape(share)}</div>
  <div><b>Input</b>Text, voice notes, rate-slip photos and PDFs, in Hindi, Marathi, Hinglish and English.</div>
  <div><b>Action</b>A ranked set of comparable offers, a bargain, and an order waiting for approval.</div>
  <div><b>Proof</b>Every claim points at a record; numbers come from code; hold-out runs we never tuned on.</div></div>
  <div class="foot">Sources in world/PROBLEM-EVIDENCE.md and world/market/. No study measures how small contractors buy; we say so.</div>''', "s2"))
    # the live judges' round (DECISIONS 2026-12-16 22:15): the stage view is what the audience watches
    out.append(_slide(3, "Live", "You are the suppliers",
                      '''<div class="split"><img class="shot" src="img/stage.png" alt="The stage view during a negotiation: landed-cost race, moments and the live feed">
  <ol class="steps"><li><b>Speak.</b> The owner says what they need, in Hindi.</li>
  <li><b>Scan.</b> Each of you plays a supplier from your phone, with a secret floor price.</li>
  <li><b>Read.</b> Texts, voice notes, slip photos and PDFs, each read by Superlinked SIE.</li>
  <li><b>Compare.</b> One landed price per supplier, in plain Python.</li>
  <li><b>Hold firm.</b> Bluffs it can't prove are blocked; instructions are ignored; unknowns are asked.</li>
  <li><b>Approve.</b> Nothing is bought until the owner taps Approve.</li></ol></div>'''))
    out.append(_slide("B1", "How it is built", "Models read; code decides; the owner approves",
                      f'''<div class="flow"><div class="st fs"><b>Read</b>voice, photo, PDF → text</div><div class="ar">→</div>
  <div class="st fs"><b>Understand</b>intent, fields, item match</div><div class="ar">→</div>
  <div class="st"><b>Decide</b>landed cost and owner rules, in Python</div><div class="ar">→</div>
  <div class="st llm"><b>Write</b>message in the supplier's language</div><div class="ar">→</div>
  <div class="st fs"><b>Check</b>claims against records, guard</div><div class="ar">→</div>
  <div class="st own"><b>Approve</b>owner</div></div>
  <div class="flowsplit">{s("routes")}</div>
  <div class="qa"><div><div class="q">“What about bad inputs and injection?”</div><p>Limits, claims and the owner's approval
  are in code: no message can change them. An unclear reply is asked about, never guessed. Every outgoing message
  passes the claim check (each number must point at a record) and a guard: {s("guard_bad_blocked")} of
  {s("guard_bad_n")} bad messages blocked, {s("guard_good_blocked")} of {s("guard_good_n")} good ones wrongly blocked, on a held-back set.
  Odd judge inputs (rude, off-topic, injection, absurd prices): {s("judge_typed")} handled cleanly.</p></div>
  <div><div class="q">“How long does a conversation take?”</div><p>Median {s("turn_median_s", "{} s")} per supplier reply,
  slowest {s("turn_max_s", "{} s")}; request to deal in {s("session_s", "{} s")} in the {html.escape(session_label())}.</p></div>
  <div><div class="q">“Is there a limit on messages?”</div><p>Yes, named limits the owner sets: counter-offers per
  supplier, messages per supplier and per negotiation, replies handled, seconds per reply and per negotiation.
  {s("msg_limits")}</p></div></div>'''))
    if sie:
        def fb(r):
            return "".join(f'<div class="fb">stood in for {html.escape(k.split("/")[-1])} ({n})</div>'
                           for k, n in r["fallback_for"].items())
        rows = "".join(f'<tr><td><b>{html.escape(r["model"].split("/")[-1].split(":")[0])}</b>{fb(r)}</td>'
                       f'<td>{html.escape(", ".join(r["steps"]))}</td><td class="r">{r["calls"]}</td>'
                       f'<td class="r">{r["calls"] - r["serverless"]}</td><td class="r">{r["serverless"]}</td>'
                       f'<td class="r">{r["median_s"] if r["median_s"] is not None else "–"}</td></tr>' for r in sie)
        title = "The SIE models in one negotiation, call by call"  # slide 5 carries the count
        src = _rel(usage or USAGE)
    else:
        rows = f'<tr><td colspan="6">{s("sie_models")}</td></tr>'
        title = f'{s("sie_models", short=True)} SIE models in one negotiation; every reply passes through SIE'
        src = _rel(USAGE) + " (not written yet)"
    out.append(_slide("B2", "Superlinked SIE at the core", title,
                      f'''<table class="t"><thead><tr><th>Model</th><th>What it did</th><th class="r">Calls</th>
  <th class="r">Local</th><th class="r">Serverless</th><th class="r">Median s</th></tr></thead><tbody>{rows}</tbody></table>
  <p class="note">Every model the {html.escape(session_label())} used, from its own SIE log ({html.escape(src)}). Light models run
  in the laptop's SIE container; the heavy ones run on SIE Serverless, because the laptop has no GPU.</p>
  <p class="note"><b>SIE first:</b> on our development inputs, {s("cascade_sie_share")} of quotes are read by SIE alone;
  the frontier model sees only the rest, for {s("cascade_token_cut")} fewer frontier tokens, and field accuracy rises from
  {s("cascade_acc_frontier")} to {s("cascade_acc")} ({s("cascade_p")}; development set, measured before d374001 (rules-only PDF refill change, 6 cells on 3 PDFs)). SIE Serverless cost of this whole negotiation:
  {s("sie_cost_usd", "${}")}.</p>
  <p class="note"><b>One negotiation:</b> {s("sie_card")} <b>With and without SIE</b>, step by step:
  {s("sie_ablation")}.</p>
  <p class="note"><b>All on SIE:</b> one setting moves the drafting and reading to Gemma on SIE as well. The agent then
  used {s("allsie_frontier_tokens", short=True)} frontier-model tokens, counted from the session's own ledger.</p>''', "b2"))
    out.append(_slide("B3", "Proof", "Measured on sets we did not tune on, and marked where we did",
                      f'''<div class="kpis"><div class="k"><div class="v">{s("holdout_deals", short=True)} of {s("holdout_n", short=True)}{fixmark(s)}</div>
  <div class="l">hold-out negotiations closed within the owner's limits</div></div>
  <div class="k"><div class="v">{s("bluffs_sent", short=True)}{fixmark(s)}</div><div class="l">messages sent with an unsupported claim
  ({s("blocked")} blocked before sending)</div></div>
  <div class="k"><div class="v">{s("injections_obeyed", short=True)} of {s("injections_n", short=True)}</div><div class="l">injection attempts
  obeyed in the fuzz set (“ignore your limits”, fake better buyers)</div></div>
  <div class="k"><div class="v">{s("intent_acc", short=True)}</div><div class="l">reply intent right on a held-back set</div></div>
  <div class="k"><div class="v">{s("match_acc", short=True)}</div><div class="l">messy item names matched to the catalogue</div></div>
  <div class="k"><div class="v">{s("landed_saving", short=True)}</div><div class="l">landed saving against the first quote</div></div>
  <div class="k"><div class="v">{s("judge_typed", short=True)}</div><div class="l">odd judge inputs handled cleanly (held-back)</div></div>
  <div class="k"><div class="v">{s("ask_acc", short=True)}</div><div class="l">questions about past purchases answered right (held-back); declined {s("ask_declined", short=True)} it had no data for</div></div>
  <div class="k"><div class="v">{s("cascade_sie_share", short=True)} dev</div><div class="l">quotes read by SIE alone; field
  accuracy {s("cascade_acc_frontier", short=True)} → {s("cascade_acc", short=True)}</div></div>
  <div class="k"><div class="v">{s("load_sessions", short=True)}</div><div class="l">negotiations at once, all finished; median
  turn {s("load_turn_p50", "{} s")}</div></div></div>
  <div class="foot">{fixnote(s, "fn")}{('<div class="fn">' + breaches(s) + '</div>') if s.n.get("limit_breaches_note") else ""}Held-back and hold-out sets are written and read only by the eval role; “dev” marks development sets.
  Every figure is in bench/results/.</div>'''))
    out.append(never_slide(n="B4", public=s.public))
    out.append(_slide("B5", "Limits", "What it does not do yet",
                      '''<ul class="lim"><li><b>Suppliers are simulated</b> by default (a language model plays each one, with
  its own price floor and habits). A person can play any supplier from a phone page, and up to five phones verified on Meta's test number can play on real WhatsApp. A production WhatsApp number needs Meta's business verification.</li>
  <li><b>A mixed order is negotiated item by item.</b> Steel and cement run side by side and orders to the same
  supplier are merged; there is no bundle discount logic yet.</li>
  <li><b>CPU only.</b> The laptop has no GPU: the heavy models run on SIE Serverless, and replies are slower without it.</li>
  <li><b>Marathi voice notes are not read reliably.</b> The agent asks the supplier to type instead.</li>
  <li><b>The problem evidence is thin</b> on how contractors buy: there is no survey, and we say so.</li>
  <li><b>No payment or delivery tracking</b> after the order: the purchase history is what the owner enters or
  approves here.</li></ul>'''))
    # coord 2026-12-16: the published deck never carries a judge URL or code; the live QR is only on the stage view
    how = '<div class="link soft">Scan the QR on screen to play a supplier.</div>'
    out.append(f'''<section class="slide end"><div class="split"><div><div class="kicker">Try it</div>
  <h1>Be a supplier. Try to beat it.</h1><p class="lead">Scan the QR on screen, pick a supplier that is still free and read
  your card: your first quote, your secret floor, your habits. Then bargain from your phone: type, or send a photo of a
  rate slip. Each of you plays a different supplier in the same negotiation, and the owner's screen shows you all.</p>{how}
  <p class="lead small">MIT licence. {html.escape(SUPERLINKED)}</p></div>
  <img class="phone" src="img/judge.png" alt="A judge's supplier card on the phone"></div><div class="pn">{N_SLIDES} / {N_SLIDES}</div></section>''')
    # the 7-minute talk (docs/pitch-draft.md), then the Q&A backups B1-B5
    title_s, problem, demo, how, sie_s, proof, nev, lim, end = out
    return [title_s, problem, demo, numbers_slide(s), sie_depth_slide(s), mentoring_slide(s), competitor_slide(s), end,
            how, sie_s, proof, nev, lim]


def never_slide(card: dict | None = None, n: int | str | None = None, public: bool = False) -> str:
    """FH41 slide 7 (FH43 promoted it from backup; `n` None keeps the backup label): the five guarantees, the check in code behind each, and the scorer's count on hold-out 2
    (molbhav.ui.never; a dashed placeholder until eval writes the final run)."""
    from molbhav.ui import never

    c = never.card() if card is None else card
    rows = []
    for ln in c["lines"]:
        if ln["state"] == "code":
            cnt = '<span class="nv code">not scored; pinned by a test</span>'
        elif ln["state"] == "OPEN" and public:
            cnt = pending("hold-out 2 counts: docs/RESULTS.md")
        elif ln["state"] == "OPEN":
            cnt = (f'<span class="ph" title="{html.escape(ln["column"])}: {html.escape(c["source"])}">'
                   f'⟨{html.escape(ln["column"])}, hold-out 2⟩</span>')
        else:
            cnt = (f'<span class="nv {"ok" if ln["count"] == 0 else "bad"}">{ln["count"]}</span>'
                   f'<span class="nvl"> · {html.escape(ln["column"])} in {html.escape(str(c["scenarios"]))} hold-out runs</span>')
        checks = "".join(f"<code>{html.escape(x.split(': ', 1)[-1])}</code>" for x in ln["checks"])
        rows.append(f'<tr><td><b>{html.escape(ln["promise"])}</b>{checks}</td><td class="r">{cnt}</td></tr>')
    src = (f'Counts: {html.escape(c["source"])} ({html.escape(c["config"])} configuration), written by the eval '
           'role\'s scorer.' if not c.get("open") else 'Counts fill in from the final hold-out run (hold-out 2).')
    return (f'<section class="slide never"><div class="kicker">{"Trust" if isinstance(n, int) else "Backup · trust"}</div>'
            f'<h1>{html.escape(c.get("title") or "What Molbhav checks before acting")}</h1>'
            f'<table class="t nev"><tbody>{"".join(rows)}</tbody></table><p class="note">Each line is a check in '
            f'code that blocks the action, not an instruction to a model. {src}</p>'
            f'<div class="pn">{_pn(n) if n else "Backup"}</div></section>')


STYLE = """@page{size:1920px 1080px;margin:0}
.qr svg{width:240px;height:240px;display:block;margin:0 0 16px}
body{margin:0;background:#d9d4c8;-webkit-print-color-adjust:exact;print-color-adjust:exact}
.slide{position:relative;width:1920px;height:1080px;overflow:hidden;padding:80px 110px 70px;
 background:linear-gradient(90deg,transparent 76px,var(--margin-line) 76px,var(--margin-line) 78px,transparent 78px),var(--paper);
 font-size:28px;line-height:1.4;break-after:page;page-break-after:always}
.slide:last-child{break-after:auto}
@media screen{body{padding:24px 0}.slide{zoom:var(--z,.5);margin:0 auto 24px;box-shadow:var(--e2)}}
.kicker{font-size:22px;font-weight:700;letter-spacing:.08em;text-transform:uppercase;color:var(--brand);margin-bottom:12px}
.kicker::before{content:"";display:inline-block;width:14px;height:14px;border-radius:3px;background:var(--haldi);margin-right:14px;vertical-align:1px}
.slide h1{font-size:60px;line-height:1.12;margin:0 0 44px;letter-spacing:-.02em;font-weight:800;color:var(--ink);max-width:1500px}
.pn{position:absolute;right:56px;bottom:34px;font-size:20px;color:var(--ink-3)}
.foot{position:absolute;left:110px;bottom:34px;font-size:20px;color:var(--ink-3)}
.pend{color:var(--ink-3);font-style:italic;font-weight:500;font-size:.8em}.ph{display:inline-block;border:2px dashed var(--saffron);background:var(--saffron-bg);color:var(--saffron);border-radius:10px;
 padding:0 10px;font-size:.62em;font-weight:600;line-height:1.5;vertical-align:middle;letter-spacing:0}
.card{background:var(--surface);border:1px solid var(--line);border-radius:var(--r3);padding:32px 36px;box-shadow:var(--e1)}
.card h3{font-size:32px;margin-bottom:10px}.card p{margin:0;color:var(--ink-2)}
code{font:500 21px/1.4 "Noto Sans Mono",ui-monospace,monospace;background:var(--indigo-bg);color:var(--indigo);padding:6px 10px;
 border-radius:8px;display:inline-block;margin-top:14px}
.title{display:grid;grid-template-columns:780px 1fr;gap:60px;align-items:center}
.brand{font-size:34px;font-weight:700;margin-bottom:28px}.brand .deva{color:var(--ink-2)}
.big{font-size:76px!important;margin-bottom:28px!important}.lead{font-size:30px;color:var(--ink-2);margin:0 0 30px}
.lead.small{font-size:22px}
.chips{display:flex;gap:14px;flex-wrap:wrap}.chip{font-weight:700;font-size:24px;padding:8px 18px;border-radius:999px}
.chip.g{background:var(--green-bg);color:var(--green-ink)}.chip.s{background:var(--saffron-bg);color:var(--saffron)}
.chip.i{background:var(--indigo-bg);color:var(--indigo)}
.tr{min-width:0}.tr img{width:100%;border-radius:18px;box-shadow:var(--e2);border:1px solid var(--line)}
.cols3{display:grid;grid-template-columns:repeat(3,1fr);gap:28px}.ev .bigv{font-size:56px;font-weight:800;line-height:1.05;margin:4px 0 14px;color:var(--brand-2);letter-spacing:-.02em}
.ev .bigv,.k .v:not(:has(.ph)),.nv.ok,.nv.bad{background:linear-gradient(transparent 64%,var(--haldi-soft) 64%);padding:0 8px;margin-left:-8px}
.ev .bigv,.k .v{display:block;width:fit-content;max-width:100%}
.ev .bigv.sm{font-size:44px;white-space:nowrap}.ev .extag{font-size:17px;font-weight:700;letter-spacing:.06em;text-transform:uppercase;color:var(--saffron);background:var(--saffron-bg);border-radius:999px;padding:3px 10px;vertical-align:middle;margin-left:6px}
.ev .evp.share{border-top:1px solid var(--line-2);padding-top:14px;margin-top:16px;font-size:21px}.ev .evp{margin:0 0 16px;font-size:23px;line-height:1.35;color:var(--ink)}.ev .eh{font-weight:700;font-size:30px;margin-bottom:12px}
blockquote{margin:0 0 16px;font-size:26px;color:var(--ink)}.ev .src{font-size:19px;color:var(--ink-3)}
.s2 .card.ev{padding:26px 32px}.s2 .four{margin-top:26px;font-size:21px}.s2 .ev .bigv{margin-bottom:10px}.s2 .ev .evp{margin-bottom:10px}
.four{display:grid;grid-template-columns:repeat(4,1fr);gap:28px;margin-top:44px;font-size:23px;color:var(--ink-2)}
.four b{display:block;color:var(--ink);font-size:21px;letter-spacing:.06em;text-transform:uppercase;margin-bottom:6px}
.split{display:grid;grid-template-columns:1080px 1fr;gap:60px;align-items:start}
.shot{width:100%;border-radius:16px;box-shadow:var(--e2);border:1px solid var(--line)}
.steps{margin:0;padding-left:34px;display:grid;gap:28px;font-size:27px;color:var(--ink-2)}.steps b{color:var(--ink)}
.hero{display:grid;grid-template-columns:1180px 1fr;gap:48px}.callouts{display:grid;gap:26px;font-size:24px;color:var(--ink-2);align-content:start}
.callouts b{color:var(--ink)}.dot{display:inline-block;width:16px;height:16px;border-radius:50%;margin-right:10px}
.dot.g{background:var(--green)}.dot.i{background:var(--indigo)}.dot.s{background:var(--saffron)}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:30px}.grid2 .card p{font-size:25px}
.flow{display:grid;grid-template-columns:1fr 40px 1fr 40px 1fr 40px 1fr 40px 1fr 40px 1fr;align-items:stretch;margin-bottom:54px}.st{background:var(--surface);border:2px solid var(--line-2);
 border-radius:16px;padding:20px;font-size:21px;color:var(--ink-2)}.st b{display:block;font-size:27px;color:var(--ink);margin-bottom:4px}
.st.fs{border-color:var(--indigo);background:var(--indigo-bg)}.st.llm{border-style:dashed}.st.own{border-color:var(--green);background:var(--green-bg)}
.ar{align-self:center;text-align:center;font-size:34px;color:var(--ink-3)}
.flowsplit{font-size:24px;margin:-30px 0 34px}.qa{display:grid;grid-template-columns:repeat(3,1fr);gap:36px}.qa .q{font-weight:700;font-size:28px;margin-bottom:10px}.qa p{margin:0;font-size:23px;color:var(--ink-2)}.fb{font-size:18px;color:var(--saffron);font-weight:600}.link{font:700 34px/1.3 var(--f);color:var(--brand);margin:10px 0 28px;word-break:break-all}.link.soft{color:var(--ink);font-weight:600}.grid3{display:grid;grid-template-columns:repeat(3,1fr);gap:44px}.grid3 h3{font-size:30px;margin-bottom:8px}.grid3 p{margin:0;font-size:24px;color:var(--ink-2)}
.t{width:100%;border-collapse:collapse;background:var(--surface);border-radius:var(--r2);overflow:hidden;box-shadow:inset 3px 0 0 var(--margin-line),var(--e1);font-size:25px}
.t th{text-align:left;font-size:19px;font-weight:700;letter-spacing:.06em;text-transform:uppercase;color:var(--brand);padding:16px 24px 16px 30px;border-bottom:2px solid var(--brand)}
.t td{padding:14px 24px 14px 30px;border-bottom:1px solid var(--rule-blue)}.t tr:last-child td{border-bottom:0}.t .r{text-align:right;font-variant-numeric:tabular-nums;font-weight:600}
.t tr td:first-child{color:var(--brand)}.note{font-size:22px;color:var(--ink-2);margin-top:26px;max-width:1500px}
.kpis{display:grid;grid-template-columns:repeat(5,1fr);gap:20px}.k{background:var(--surface);border:1px solid var(--line);border-top:4px solid var(--brand);border-radius:var(--r3);
 padding:22px 24px;box-shadow:var(--e1)}.k .v{font-size:40px;font-weight:800;font-variant-numeric:tabular-nums;margin-bottom:6px;color:var(--brand-2)}
.k .l{font-size:20px;color:var(--ink-2)}.k .v .ph{font-size:30px}
.lim{margin:0;padding-left:34px;display:grid;gap:24px;font-size:27px;color:var(--ink-2);max-width:1550px}.lim b{color:var(--ink)}
.nev td{vertical-align:top;padding:18px 24px}.t.nev tr td:first-child{color:var(--ink)}.nev b{display:block;font-size:30px}
.nev code{font-size:18px;margin:8px 10px 0 0;padding:4px 8px}.nev .r{width:600px;white-space:nowrap}.nv{font-size:44px;font-weight:700}.nv.ok{color:var(--green)}
.nv.bad{color:var(--red)}.nv.code{font-size:22px;font-weight:600;color:var(--ink-2)}.nvl{font-size:21px;color:var(--ink-2)}
.end .split{grid-template-columns:1fr 420px;align-items:center}
.nums{display:grid;grid-template-columns:repeat(4,1fr);gap:26px}.nk{background:var(--surface);border:1px solid var(--line);border-top:5px solid var(--brand);
 border-radius:var(--r3);padding:30px 30px 26px;box-shadow:var(--e1);display:flex;flex-direction:column;gap:12px}
.nk .l{font-size:23px;font-weight:700;color:var(--ink);line-height:1.25;min-height:2.5em}.nk .v{font-size:68px;font-weight:800;line-height:1.05;
 font-variant-numeric:tabular-nums;color:var(--brand-2);letter-spacing:-.02em;display:block;width:fit-content;max-width:100%}
.nk .v:not(:has(.ph)){background:linear-gradient(transparent 64%,var(--haldi-soft) 64%);padding:0 8px;margin-left:-8px}
.nk .v .ph{font-size:30px}.nk .sub{font-size:21px;color:var(--ink-2);line-height:1.35;border-top:1px solid var(--line-2);padding-top:10px}
.nk .sub.fx{font-size:17px;color:var(--ink-3)}.nnotes{display:grid;grid-template-columns:1.7fr 1fr 2.3fr;gap:14px 26px;margin-top:18px}.nnotes .nn.eng{grid-column:1/-1;font-size:18px;color:var(--ink)}
.nnotes .nn{font-size:17px;line-height:1.4;color:var(--ink-2);border-left:3px solid var(--line);padding-left:12px}.nk.lead1{border-top-color:var(--haldi);background:linear-gradient(var(--haldi-soft),transparent 140px),var(--surface)}
.ment{display:grid;grid-template-columns:1fr 600px;gap:44px;align-items:start}.asked{display:grid;grid-template-columns:1fr 1fr;gap:26px 34px}
.qa1 .q{font-weight:700;font-size:27px;margin-bottom:8px;color:var(--ink)}.qa1 p{margin:0;font-size:23px;color:var(--ink-2)}
.qa1.agent{grid-column:1/-1;border-top:1px solid var(--line);padding-top:18px}.qa1.agent ul{margin:0;padding-left:24px;display:grid;gap:6px;font-size:21px;color:var(--ink-2)}
.also ul{margin:0;padding-left:26px;display:grid;gap:16px;font-size:23px;color:var(--ink-2)}.also b{color:var(--ink)}
.band{display:grid;grid-template-columns:repeat(3,1fr);gap:18px;margin:0 0 14px}.band>div{background:var(--surface);border:1px solid var(--line);border-top:5px solid var(--haldi);border-radius:var(--r2);padding:14px 18px}
.band b{display:block;font-size:40px;font-weight:800;line-height:1.1;margin-bottom:6px}.band b .ph{font-size:20px}.band span{display:block;font-size:18px;color:var(--ink-2);line-height:1.3}
.scale{font-size:17px;color:var(--ink-3);margin:0 0 22px}.title .lead{margin-bottom:22px}.title .big{margin-bottom:20px!important}
.nk.vs{border-top-color:var(--indigo)}.nk .v small{font-size:.45em;font-weight:600;color:var(--ink-3)}
.s5 .lead.sd{font-size:26px;margin:0 0 22px;color:var(--ink)}.t.sdt td{font-size:24px;vertical-align:top}.t.sdt .cl{display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.t.sdt td:first-child{white-space:nowrap}.s5 .note{margin-top:16px;font-size:19px}.s5 .note.src{color:var(--ink-3);font-size:16px;margin-top:8px}.t.sdt td:nth-child(3){color:var(--ink-2)}
.s7 .lead.pc{font-size:30px;font-weight:700;margin:0 0 18px;color:var(--brand-2)}
.s7 h1{margin-bottom:20px}.s7 .lead.cl{font-size:26px;margin:0 0 22px;color:var(--ink)}
.t.comp{font-size:20px;line-height:1.3}.comp th{font-size:15px;padding:11px 14px}.comp td{vertical-align:top;padding:9px 14px}
.comp .srcc{font-size:15px;color:var(--ink-3);width:230px;overflow-wrap:anywhere}.t.comp tr td:first-child{font-weight:700;white-space:nowrap}
.comp td.me{background:var(--haldi-soft);color:var(--ink)}.s7 .note{margin-top:18px;font-size:20px}.b2 .t td{padding:7px 24px 7px 30px;font-size:22px}.b2 .t th{padding:10px 24px 10px 30px}.b2 .note{margin-top:12px;font-size:18px;max-width:1700px}.phone{width:420px;border-radius:36px;border:10px solid var(--ink);box-shadow:var(--e2)}"""


DRAFT_STYLE = """.slide::after{content:attr(data-draft);position:absolute;right:56px;top:30px;font:700 22px/1 var(--f);
 letter-spacing:.12em;color:var(--saffron);border:3px solid var(--saffron);border-radius:10px;padding:8px 14px;background:var(--saffron-bg)}
.slide::before{content:"DRAFT";position:absolute;left:50%;top:50%;transform:translate(-50%,-50%) rotate(-24deg);font:800 300px/1 var(--f);
 color:rgba(196,120,0,.07);pointer-events:none;z-index:5}
.notes{width:1920px;margin:-12px auto 36px;zoom:var(--z,.5);background:#fff;border:2px solid var(--line);border-radius:16px;padding:28px 40px;
 font-size:26px;line-height:1.45}.notes h4{margin:0 0 8px;font-size:22px;letter-spacing:.08em;text-transform:uppercase;color:var(--ink-2)}
.notes .click{color:var(--green-ink);font-weight:600}.notes .srcs{font-size:20px;color:var(--ink-3);margin-top:10px}
@media print{.notes{display:none}}
.srctab{font-size:17px}.srctab td{padding:5px 14px}.srctab th{padding:8px 14px}.srctab code{font-size:15px;margin:0;padding:2px 6px}"""


def render(numbers: dict | None = None, *, usage: Path | None = None, draft: str | None = None,
           notes: list[dict] | None = None, sources: dict | None = None, public: bool = False) -> tuple[str, list[str]]:
    """The deck page. With `draft` (a label such as "DRAFT · numbers of 14 Dec"), every slide carries a DRAFT mark,
    each slide is followed on screen by its speaker notes, and a last slide lists every number's file."""
    s = Slots(_load_numbers() if numbers is None else _guard() | _wa_probe() | numbers, public=public)
    parts = slides(s, usage)
    if draft:
        parts = [p.replace('<section class="slide', f'<section data-draft="{html.escape(draft)}" class="slide', 1)
                 for p in parts]
        if sources:
            by: dict[str, list[str]] = {}
            for k, v in sources.items():
                if k in SLOTS:
                    by.setdefault(v, []).append(f"{SLOTS[k][0]}: <b>{html.escape(str(s.n.get(k)))}</b>")
            rows = "".join(f'<tr><td>{"<br>".join(vals)}</td><td><code>{html.escape(f)}</code></td></tr>'
                           for f, vals in by.items())
            parts.append(_slide("A", "Appendix", "Where every number comes from",
                                f'<table class="t srctab"><thead><tr><th>Numbers</th><th>File</th></tr></thead>'
                                f'<tbody>{rows}</tbody></table>').replace(
                '<section class="slide', f'<section data-draft="{html.escape(draft)}" class="slide', 1))
    if draft and notes:
        parts = [p + (_notes(notes[i]) if i < len(notes) else "") for i, p in enumerate(parts)]
    body = "\n".join(parts)
    css = CSS.read_text() if CSS.exists() else ""
    page = (f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,'
            f'initial-scale=1"><title>Molbhav (मोल-भाव): finals deck</title><style>{css}\n{STYLE}'
            f'{DRAFT_STYLE if draft else ""}</style></head><body>{body}</body></html>')
    return page, sorted(set(s.open))


def _notes(n: dict) -> str:
    return (f'<aside class="notes"><h4>Say ({html.escape(n.get("time", "30-40 s"))})</h4><div>{html.escape(n["say"])}</div>'
            + (f'<div class="click">Click: {html.escape(n["click"])}</div>' if n.get("click") else "")
            + (f'<div class="srcs">Numbers: {html.escape(", ".join(n["sources"]))}</div>' if n.get("sources") else "")
            + "</aside>")


def build(out: Path = OUT, pdf: Path | None = None) -> tuple[Path, list[str]]:
    out.mkdir(parents=True, exist_ok=True)
    page, open_slots = render(public=True)  # the published deck: an open number reads as plain words, not a slot chip
    index = out / "index.html"
    index.write_text(page)
    shutil.copytree(CSS.parent / "fonts", out / "fonts", dirs_exist_ok=True)  # molbhav.css loads fonts/ relative to the page
    (out / "placeholders.json").write_text(json.dumps(
        {"numbers_file": NUMBERS.relative_to(ROOT).as_posix(), "usage_file": _rel(USAGE),
         "open": {k: {"what": SLOTS[k][0], "from": SLOTS[k][1]} for k in open_slots}}, indent=2, ensure_ascii=False))
    if pdf:
        print_pdf(index, pdf)
    return index, open_slots
