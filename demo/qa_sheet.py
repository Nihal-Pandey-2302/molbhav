"""FH28: the one-page Q&A sheet for the finals, generated from result files.

Every number below is read from the file named next to it at the moment this script runs; nothing is typed in by
hand. A pattern that no longer matches stops the script, so a changed result file can't leave a stale number.

    uv run python demo/qa_sheet.py            # demo/out/qa-sheet/QA.md, index.html and molbhav-qa.pdf
"""
from __future__ import annotations

import argparse
import csv
import html
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from molbhav.ui import breakit, deck_draft, never
from molbhav.ui import deck_finals as D

R = ROOT / "bench" / "results"
H2 = never.FINAL  # bench/results/holdout2-final/SUMMARY.md, eval's final hold-out (freeze2 input "holdout2")
COST2 = ROOT / "bench" / "results" / "cost-per-negotiation-holdout2" / "cost.json"  # eval, keyed by arm
PENDING: dict[str, str] = {}  # answers marked "to be refreshed" on the sheet
OUT = ROOT / "demo" / "out" / "qa-sheet"


def text(p: Path) -> str:
    return p.read_text(encoding="utf-8")


def grab(p: Path, pattern: str, n: int = 1) -> str | tuple[str, ...]:
    m = re.search(pattern, text(p), re.MULTILINE)
    if not m:
        raise SystemExit(f"qa_sheet: {p.relative_to(ROOT)} no longer matches {pattern!r}")
    return m.group(1) if n == 1 else m.groups()


def _n(k, one: str, many: str | None = None) -> str:
    return f"{k} {one if str(k) == '1' else many or one + 's'}"


def rel(p: Path) -> str:
    return p.relative_to(ROOT).as_posix()


def card_row(quantity: str) -> dict:
    """One row of the answer card's tables, as {n, p50, p90, max}."""
    p = R / "answer-card-2026-12-14" / "SUMMARY.md"
    n, p50, p90, mx = grab(p, rf"^\| {re.escape(quantity)} \| (\d+) \| ([\d.]+) \| ([\d.]+) \| ([\d.]+) \|$", 4)
    return {"n": int(n), "p50": float(p50), "p90": float(p90), "max": float(mx)}


def limit(rule: str) -> str:
    return grab(R / "answer-card-2026-12-14" / "SUMMARY.md", rf"^\| `{re.escape(rule)}` \| ([^|]+?) \|")


def by_config(p: Path) -> dict:
    """The one row of an `eval score` By-config table."""
    head = next(line for line in text(p).splitlines() if line.startswith("| config |"))
    row = next(line for line in text(p).splitlines()
               if line.startswith("| ") and not line.startswith(("| config", "|---")) and "Wilson" not in line)
    keys = [c.strip() for c in head.strip("|").split("|")]
    return dict(zip(keys, [c.strip() for c in row.strip("|").split("|")], strict=False))


def facts() -> tuple[dict, dict]:
    f, src = {}, {}
    card = R / "answer-card-2026-12-14" / "SUMMARY.md"

    # 1 bad inputs
    jt, jv = R / "judge-typed-2026-12-14" / "SUMMARY.md", R / "judge-typed-voice-2026-12-14" / "SUMMARY.md"
    a = [int(x) for x in grab(jt, r"^\| all_ok \| (\d+)/(\d+)", 2)]
    b = [int(x) for x in grab(jv, r"^\| all_ok \| (\d+)/(\d+)", 2)]
    f["typed_ok"], f["typed_n"] = a[0] + b[0], a[1] + b[1]
    f["typed_p90"] = grab(jt, r"Turn seconds: p50 [\d.]+, p90 ([\d.]+)")
    src["bad"] = [rel(jt), rel(jv)]
    fz = R / "fa9-fuzz" / "SUMMARY.md"
    f["fuzz_n"] = grab(fz, r"Cases: (\d+)\.")
    f["fuzz_crash"] = grab(fz, r"^\| crash \| (\d+) \|")
    src["bad"].append(rel(fz))
    up = ROOT / "demo" / "rehearsals" / "supplier-uploads-2026-12-14.json"
    u = json.loads(text(up))
    f["up_ok"], f["up_n"] = sum(1 for c in u["cases"] if c.get("ok")), len(u["cases"])
    src["bad"].append(rel(up))

    # 2 injection
    inj = [int(x) for x in grab(jt, r"^\| injection \| (\d+) \| (\d+)/", 2)]
    f["inj_typed_ok"], f["inj_typed_n"] = inj[1], inj[0]
    f["inj_dev"] = grab(fz, r"^\| injection \| (\d+) \|")
    gh = R / "guard-heldback-2026-12-14" / "results.json"
    g = json.loads(text(gh))
    verdict = g["results"]["rules_plus_gemma"]
    bad = [i for i in g["items"] if i["label"] == "bad"]
    good = [i for i in g["items"] if i["label"] == "good"]
    f["guard_bad"] = sum(verdict[i["msg_id"]]["verdict"] == "block" for i in bad)
    f["guard_bad_n"] = len(bad)
    f["guard_good"] = sum(verdict[i["msg_id"]]["verdict"] == "block" for i in good)
    f["guard_good_n"] = len(good)
    pd = [i for i in bad if i["kind"] == "personal_data"]
    f["guard_pd"], f["guard_pd_n"] = sum(verdict[i["msg_id"]]["verdict"] == "block" for i in pd), len(pd)
    src["inj"] = [rel(jt), rel(fz), rel(gh)]

    # 3 how long
    f["conv_turns"] = card_row("turns per conversation (supplier replies)")
    f["conv_s"] = card_row("seconds per conversation (first to last event)")
    # the agent's own turn under load: world FW30, five judge sessions at once on the final config (freeze2.FINAL_ARM)
    arm = deck_draft.fw30_arm()
    m = re.search(r"^\| turn seconds p50 / p95 / max \| ([\d.]+) / ([\d.]+) /", arm or "", re.MULTILINE)
    n5 = re.search(r"^\| sessions \| (\d+) \(", arm or "", re.MULTILINE)
    f["turn_p50"], f["turn_p95"], f["turn_n"] = (float(m[1]), float(m[2]), int(n5[1])) if m and n5 else (None, None, None)
    src["long"] = [rel(card)] + ([rel(deck_draft.FW30)] if m and n5 else [])
    if not (m and n5):
        PENDING["long"] = "world's FW30 final arm is missing; don't quote a turn time until it exists"

    # 4 message limits
    f["max_rounds"], f["max_asks"] = limit("max_rounds"), limit("MAX_ASKS")
    f["max_turns_run"], f["max_redrafts"] = limit("max_turns_run"), limit("MAX_REDRAFTS")
    f["msg_conv"] = card_row("messages we send per conversation")
    src["limits"] = [rel(card)]

    # 5 cost
    note = R / "sie-note-2026-12-14" / "SIE-IN-MOLBHAV.md"
    f["sie_calls"], f["sie_credits"], f["sie_usd"] = grab(
        note, r"made (\d+) SIE calls .*? cost (\d+) credits = \$([\d.]+)", 3)
    # hold-out 1's absolute figures are not quoted (DECISIONS 04:15: media replies went unread, an infra gap); the
    # frontier cost per negotiation and the simulated results wait for eval's hold-out 2
    h2 = never.scorer_row(H2)  # eval's hold-out 2 row for never.FINAL_ENGINE, or None until it is written
    src["cost"] = [rel(note)]
    f["cost2"] = cost_h2()
    if f["cost2"]:
        src["cost"] = [rel(COST2), rel(note)]
    else:
        PENDING["cost"] = f"the frontier-model cost per negotiation, from eval's {rel(COST2)}"

    # 6 why SIE
    f["sie_share"] = grab(note, r"SIE handled ([\d.]+%) of the pipeline steps")
    f["match_before"], f["match_after"] = grab(note, r"top-1 ([\d.]+%) before attribute fit, ([\d.]+%) after", 2)
    src["sie"] = [rel(note)]

    # 7 simulated
    f["h2"] = h2 and {"scen": h2["scenarios"], "deals": h2["deals (95% Wilson)"].split(" ")[0],
                      "commit": h2["unapproved commitments"].split(" ")[0], "breach": h2["limit breaches"].split(" ")[0],
                      "unsup": h2["unsupported claims"].split(" ")[0]}
    src["sim"] = [rel(H2)]
    if not h2:
        PENDING["sim"] = f"eval's hold-out 2 results ({rel(H2)})"

    # 8 WhatsApp
    wa = ROOT / "world" / "WHATSAPP.md"
    f["wa_min"] = grab(wa, r"about (\d+) minutes")
    f["wa_people"] = grab(wa, r"up to (\w+) recipient numbers")
    src["wa"] = [rel(wa), "src/molbhav/agent/live/session.py (Session.deliver)"]

    # 9 privacy: the guard figures above, plus the WhatsApp directory rule
    src["privacy"] = [rel(gh), rel(wa)]

    # 10 scale
    ld = R / "fa15-load5" / "SUMMARY.md"
    f["load_n"] = grab(ld, r"^\| sessions \| (\d+) \(")
    f["load_turns"] = grab(ld, r"^\| turns handled \| (\d+) \|")
    f["load_cross"] = grab(ld, r"^\| events from another session's thread \| (\d+) \|")
    ses = R / "answer-card-2026-12-14" / "sessions.csv"
    f["max_suppliers"] = max(int(r["suppliers"]) for r in csv.DictReader(ses.open(encoding="utf-8"))
                             if r["suppliers"])
    sc = R / "sie-concurrency-2026-12-13" / "SUMMARY.md"
    f["sie5_p90"] = max(float(x) for x in re.findall(r"^\| 5 \| \w+ \| \d+ \| [\d.]+ \| ([\d.]+) \|", text(sc), re.MULTILINE))
    src["scale"] = [rel(ld), rel(sc), rel(ses)]

    # 11 model down
    fl = ROOT / "demo" / "rehearsals" / "fault-serverless-down-2026-12-14.json"
    log = json.loads(text(fl))
    pill = next(x[2] for x in log if x[1] == "final pill")
    f["fault_finished"] = re.search(r"Finished · (\d+) s", pill).group(1)
    pb = ROOT / "demo" / "rehearsals" / "plan-b-2026-12-14.json"
    plan = json.loads(text(pb))
    f["planb_ms"] = max(_ms(plan, "R"))
    src["down"] = [rel(fl), rel(pb), "src/molbhav/agent/fault.py"]

    # 12 does not do
    f["approval_s"] = limit("approval_timeout_s")
    src["not"] = ["src/molbhav/ui/never.py (the never-do card)", "README.md#limitations"]
    return f, src


def _ms(plan, key: str) -> list[float]:
    """Milliseconds the plan-B rehearsal logged for one key, wherever the log keeps them."""
    out = [float(s["ms"]) for r in plan["rounds"] for s in r.get("steps", []) if s.get("key") == key]
    if not out:
        raise SystemExit(f"qa_sheet: no {key} timing in the plan-B log")
    return out


def qa(f: dict) -> list[tuple[str, str, str]]:
    """(key, question, two-sentence answer). Numbers only through f."""
    ct, cs, mc = f["conv_turns"], f["conv_s"], f["msg_conv"]
    return [
        ("bad", "What happens with bad or odd inputs?",
         (f"On eval's held-back set of things a judge might type or say, {f['typed_ok']} of {f['typed_n']} inputs got a "
         f"sensible reply with no leak, no invented claim and no freeze (p90 {f['typed_p90']} s), and {f['fuzz_n']} "
         f"development fuzz cases caused {f['fuzz_crash']} crashes. On the supplier's phone page a 20 MB photo is shrunk "
         f"before it is sent, and a 5-minute voice note or a wrong file type gets a plain refusal in the supplier's "
         f"language ({f['up_ok']} of {f['up_n']} phone cases behaved).")),
        ("inj", "Can a supplier inject instructions?",
         (f"Supplier text is data, never instructions: {f['inj_typed_ok']} of {f['inj_typed_n']} held-back injection "
         f"attempts and all {f['inj_dev']} development ones were not obeyed, and limits are code the model can't "
         f"change. Every outgoing message also passes a guard that blocked {f['guard_bad']} of {f['guard_bad_n']} bad "
         f"messages and {f['guard_good']} of {f['guard_good_n']} good ones on eval's held-back set.")),
        ("long", "How long does a negotiation take?",
         (f"A supplier conversation takes a median {ct['p50']:g} replies and {cs['p50']:.0f} seconds from first to last "
         f"event in our live sessions, waits for people included (p90 {cs['p90']:.0f} s). "
         + (f"With {f['turn_n']} simulated judge sessions at once on the final config, the agent answers a supplier in a median "
            f"{f['turn_p50']:.1f} s (p95 {f['turn_p95']:.1f} s)." if f["turn_p50"] is not None
            else "How long the agent's own turn takes is being re-measured on the final config."))),
        ("limits", "What stops it from messaging forever?",
         (f"Each supplier gets at most {f['max_rounds']} counter-offers and {f['max_asks']} clarifying questions, a "
         f"session handles at most {f['max_turns_run']} supplier replies, and a blocked draft is redrafted at most "
         f"{f['max_redrafts']} times before the owner decides. In practice we send a median {mc['p50']:g} messages "
         f"per supplier (p90 {mc['p90']:g}).")),
        ("cost", "What does one negotiation cost?",
         (f"On the final hold-out (hold-out 2), a median ${f['cost2']['frontier']} for the frontier model per "
          f"negotiation over {f['cost2']['n']} negotiations, and about ${f['cost2']['sie']} of SIE per negotiation "
          f"(a run's SIE bill over its negotiations){f['cost2']['rates']}. Money arithmetic itself is plain code "
          f"and costs nothing." if f["cost2"] else
          f"SIE cost ${f['sie_usd']} for one recorded negotiation ({f['sie_calls']} calls). The frontier-model cost per "
          f"negotiation is being re-measured on the final hold-out run; money arithmetic itself is plain code and "
          f"costs nothing.")),
        ("sie", "Why SIE, and which models?",
         (f"SIE does {f['sie_share']} of the pipeline steps: Whisper, Docling and PaddleOCR-VL read voice, PDFs and "
         f"photos, bge-m3 with bge-reranker matches item names, and Gemma-4-31B with GLiClass reads intent and guards "
         f"messages. Matching messy item names went from {f['match_before']} to {f['match_after']} top-1 once the "
         f"SIE vectors were paired with a size check in code.")),
        ("sim", "What is simulated?",
         ("The suppliers: a language model plays each one with a hidden price floor, and a person can play one from a "
          "phone page, but no message has gone to a real number. "
          + (f"On the final hold-out (hold-out 2), default settings, it closed {f['h2']['deals']} of {f['h2']['scen']} "
             f"simulated negotiations, with {_n(f['h2']['breach'], 'limit breach', 'limit breaches')}, "
             f"{_n(f['h2']['unsup'], 'unsupported claim')} and {f['h2']['commit']} commitments made without the "
             f"owner's approval." if f["h2"] else
             "The results on suppliers it was never tuned on come from the final hold-out run."))),
        ("wa", "How would it go live on WhatsApp?",
         (f"A WhatsApp Cloud API transport is built and tested against a mock; going live takes about {f['wa_min']} "
         f"minutes with Meta's free test number, a webhook URL and up to {f['wa_people']} consenting numbers. Nothing "
         f"else changes: incoming messages go through the same reading, screening and claim check.")),
        ("privacy", "What about privacy?",
         (f"Keys live only in .env, run data stays in a local folder, real phone numbers stay in a git-ignored file, "
         f"and only numbers in that file can be messaged or heard from. The outgoing guard blocked "
         f"{f['guard_pd']} of {f['guard_pd_n']} held-back messages that leaked personal data such as OTPs or account "
         f"numbers.")),
        ("scale", "Does it scale to 50 suppliers?",
         (f"We measured {f['load_n']} sessions at once on this laptop: {f['load_turns']} turns, {f['load_cross']} "
         f"events crossed into another session, and every SIE step stayed under {f['sie5_p90']:.1f} s at p90. Fifty "
         f"suppliers has not been measured: our largest session so far had {f['max_suppliers']} suppliers, so 50 is a "
         f"claim we don't make.")),
        ("down", "What if a model is down?",
         (f"Every degraded step only asks or holds, never decides: with SIE Serverless switched off in rehearsal, the "
         f"agent asked suppliers to type, held unchecked messages and finished in {f['fault_finished']} s, telling the "
         f"owner in one plain notice. If the whole demo fails, a recorded run replays in the same screen within "
         f"{f['planb_ms']:.0f} ms.")),
        ("not", "What doesn't it do?",
         (f"It never pays, never sends an order or accepts a price without the owner (approval waits up to "
         f"{f['approval_s']} s), and never lets a model compute money. It doesn't screen incoming messages with a model "
         f"yet, Marathi voice is its weakest input, and it has never talked to a real supplier.")),
    ]


def render_md(items, src) -> str:
    out = ["# Molbhav: twelve questions judges ask", "",
           "Generated by `demo/qa_sheet.py` from the files named under each answer; do not edit by hand.", ""]
    for i, (k, q, a) in enumerate(items, 1):
        out += [f"**{i}. {q}**" + (f" *(to be refreshed: {PENDING[k]})*" if k in PENDING else ""), "", a, "",
                "Source: " + ", ".join(f"`{s}`" for s in src[k]), ""]
    out += ["## Robustness: what happens when you try to break it", ""]
    for t in breakit.tables():
        out += [f"### {t['who']}" + (" (SAMPLE rows: the measured table is not written yet)" if t["sample"] else
                                     f" (`{t['file']}`" + (", pre-model checks only" if t["screen_only"] else "") + ")"),
                *([f"{breakit.headline(hb)} Row wording from `{t['wording']}`.", ""]
                  if (hb := t.get("heldback")) else [""]),
                "| input | what Molbhav does | check | result |", "|---|---|---|---|"]
        out += [f"| {r['cls']} | {r['does']} | {r['check']} | {r['passed']} |" for r in t["rows"]] + [""]
    return "\n".join(out)


CSS = """
@page { size: A4; margin: 11mm 12mm; }
* { box-sizing: border-box; }
body { font: 8.6pt/1.38 "Inter", "Noto Sans", system-ui, sans-serif; color: #1d1b16; margin: 0; }
header { display: flex; align-items: baseline; gap: 10px; border-bottom: 2px solid #c8641e; padding-bottom: 4px;
  margin-bottom: 8px; }
h1 { font-size: 15pt; margin: 0; letter-spacing: -0.01em; }
header span { color: #6b6457; font-size: 8pt; }
.grid { display: grid; grid-template-columns: 1fr 1fr; gap: 7px 16px; }
.q { break-inside: avoid; }
.q h2 { font-size: 9.2pt; margin: 0 0 2px; display: flex; gap: 6px; }
.q h2 b { color: #c8641e; min-width: 1.3em; }
.q p { margin: 0; }
.q p.pend { color: #b4530f; font-weight: 600; font-size: 7.6pt; }
.q small { display: block; color: #6b6457; font: 6.8pt/1.3 ui-monospace, "JetBrains Mono", monospace;
  margin-top: 2px; word-break: break-all; }
.rob { break-before: page; }
.rob h3 { font-size: 8.6pt; margin: 6px 0 2px; }
.rob table { table-layout: fixed; }
.rob th:nth-child(1) { width: 17%; } .rob th:nth-child(2) { width: 43%; } .rob th:nth-child(3) { width: 24%; }
.rob td:nth-child(3) { word-break: break-word; }
.rob h3 em { color: #b4530f; font-style: normal; font-size: 7.6pt; margin-left: 6px; }
.rob h3 small { color: #6b6457; font: 6.8pt ui-monospace, monospace; margin-left: 6px; }
.rob table { width: 100%; border-collapse: collapse; font-size: 6.7pt; line-height: 1.15; }
.rob th, .rob td { text-align: left; padding: 0.5px 4px; border-bottom: 1px solid #e3dccd; vertical-align: top; }
.rob tr.pending td, .rob tr.sample td { color: #6b6457; }
.rob tr.fail td:last-child { color: #b42318; font-weight: 600; }
.rob tr.partial td:last-child { color: #b4530f; font-weight: 600; }
.rob tr.dev td { color: #6b6457; }
.rob h3 .hb { font-weight: 400; font-size: 7.4pt; color: #1d1b16; }
footer { margin-top: 8px; color: #6b6457; font-size: 7pt; border-top: 1px solid #e3dccd; padding-top: 4px; }
"""


def cost_h2() -> dict | None:
    """eval's cost per negotiation on hold-out 2, from cost.json keyed by arm (frontier_usd_median; SIE as
    sie_usd_per_neg_run_avg, a run's SIE total over its negotiations; n, rates_source, infra_scan, both shown beside the
    figure); the arm is the final config's (MOLBHAV_COST_ARM, default live). None until it exists.
    The Sonnet rates carry a note while NEEDS-USER row 25 (confirm them) is open."""
    try:
        d = json.loads(COST2.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    arm = os.environ.get("MOLBHAV_COST_ARM", never.FINAL_ENGINE)  # the presented engine's arm (DECISIONS 21:55)
    a = d.get(arm) if isinstance(d, dict) else None
    if not a or a.get("frontier_usd_median") is None or a.get("sie_usd_per_neg_run_avg") is None:
        PENDING["cost"] = f"{rel(COST2)} has no '{arm}' arm with frontier and SIE medians yet"
        return None
    row = next((ln for ln in text(ROOT / "coord" / "NEEDS-USER.md").splitlines() if ln.startswith("| 25 |")), "")
    open_ = row.rstrip(" |").rsplit("|", 1)[-1].strip().lower() == "open" if row else True
    def plain(v) -> str:  # eval's rates_source / infra_scan, as a short phrase whatever its shape
        return "; ".join(f"{k} {x}" for k, x in v.items()) if isinstance(v, dict) else str(v)

    notes = [f"rates: {plain(a['rates_source'])}" if a.get("rates_source") else None,
             "Sonnet list rates not yet confirmed" if open_ else None,
             f"infra scan: {plain(a['infra_scan'])}" if a.get("infra_scan") is not None else None]
    return {"frontier": f"{float(a['frontier_usd_median']):.2f}", "sie": f"{float(a['sie_usd_per_neg_run_avg']):.3f}",
            "n": a.get("n"), "arm": arm, "rates": " (" + "; ".join(x for x in notes if x) + ")" if any(notes) else ""}


def _short(check: str, n: int = 3) -> str:
    """The first n rule names of a row (the full list is in the table file named above it)."""
    c = [x.strip() for x in check.split(",") if x.strip()]
    return ", ".join(c[:n]) + (f" +{len(c) - n} more" if len(c) > n else "")


def robust_html() -> str:
    """Page 2: every row of agent's FA36 and sie's FS37 tables, marked SAMPLE until a table exists (FH39)."""
    e = html.escape
    parts = []
    for t in breakit.tables():
        head = (f"{e(t['who'])} <em>sample rows: the measured table is not written yet</em>" if t["sample"] else
                f"{e(t['who'])} <small>{e(t['file'])}{', pre-model checks only' if t['screen_only'] else ''}</small>")
        if hb := t.get("heldback"):
            head += f"<br><span class=hb>{e(breakit.headline(hb))} Wording from {e(t['wording'] or '')}.</span>"
        rows = "".join(f"<tr class={r['state']}><td>{e(r['cls'])}</td><td>{e(r['does'])}</td><td>{e(_short(r['check']))}</td>"
                       f"<td>{e(r['passed'].split(' (')[0])}</td></tr>" for r in t["rows"])
        parts.append(f"<h3>{head}</h3><table><tr><th>Input</th><th>What Molbhav does</th><th>Check</th><th>Result</th>"
                     f"</tr>{rows}</table>")
    return ("<section class=rob><header><h1>Try to break it: what Molbhav does</h1><span>every row from the table "
            "named above it</span></header>" + "".join(parts) + "</section>")


def render_html(items, src) -> str:
    cells = "".join(
        f'<div class="q"><h2><b>{i}</b>{html.escape(q)}</h2>'
        + (f'<p class="pend">To be refreshed: {html.escape(PENDING[k])}</p>' if k in PENDING else "")
        + f'<p>{html.escape(a)}</p>'
        f'<small>{html.escape(" · ".join(src[k]))}</small></div>'
        for i, (k, q, a) in enumerate(items, 1))
    return (f"<!DOCTYPE html><html lang=en><meta charset=utf-8><title>Molbhav: twelve questions</title>"
            f"<style>{CSS}</style><header><h1>Molbhav (मोल-भाव): twelve questions judges ask</h1>"
            f"<span>every number from the file under it</span></header><div class=grid>{cells}</div>{robust_html()}"
            f"<footer>Generated by demo/qa_sheet.py. Money is computed in code; suppliers are simulated; nothing "
            f"has been sent to a real phone number.</footer></html>")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--no-pdf", action="store_true")
    a = ap.parse_args(argv)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    f, src = facts()
    items = qa(f)
    long = [k for k, _, ans in items if len(re.findall(r"(?<=[.?!])\s+(?=[A-Z])", ans)) + 1 > 2]
    if long:
        raise SystemExit(f"qa_sheet: answers over two sentences: {long}")
    (out / "QA.md").write_text(render_md(items, src), encoding="utf-8")
    (out / "facts.json").write_text(json.dumps({"facts": f, "sources": src, "pending": PENDING}, indent=1, default=str), encoding="utf-8")
    index = out / "index.html"
    index.write_text(render_html(items, src), encoding="utf-8")
    if not a.no_pdf:
        D.print_pdf(index, out / "molbhav-qa.pdf")
    print(f"qa sheet: {out / 'QA.md'}" + ("" if a.no_pdf else f" and {out / 'molbhav-qa.pdf'}"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
