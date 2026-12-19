"""The pitch deck: HTML slides (1920x1080 each) in docs/deck/, printed to docs/molbhav-deck.pdf.

Like the README's generated blocks, every number on a slide is read from a file another script wrote
(eval's hold-out and development summaries, the SIE usage summary, the demo run folders, the guard and
speech checks); nothing here computes a metric. A missing file renders "n/a", never a made-up number.
The owner's-screen picture is a frame of demo/demo-final.mp4 (a part with no phone number or GSTIN).
"""

from __future__ import annotations

import html
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from molbhav.ui import readme as R
from molbhav.ui.demo import facts

ROOT = R.ROOT
OUT = ROOT / "docs" / "deck"
PDF = ROOT / "docs" / "molbhav-deck.pdf"
VIDEO = ROOT / "demo" / "demo-final.mp4"
# The owner's screen on slide 4 is a frame of the video: the recorder's still of the beat named in the
# storyboard's `deck_still`, copied to demo/deck-still.png by demo/build.py (nothing on it needs redacting).
STILL = ROOT / "demo" / "deck-still.png"
STORYBOARD = ROOT / "demo" / "storyboard.json"
SHOT = "screen.jpg"
REPO = "https://github.com/Nihal-Pandey-2302/molbhav"
PAGES = "https://nihal-pandey-2302.github.io/molbhav/"
YOUTUBE = "https://youtu.be/-5n5E1i2t0w"  # the upload of demo/demo-final.mp4
VIDEO_FILE = f"{REPO}/blob/main/demo/demo-final.mp4"
LINKS = [("Code", REPO), ("Replay (no install)", PAGES), ("Video", YOUTUBE), ("Slides", f"{PAGES}molbhav-deck.pdf")]
SUPERLINKED = "Superlinked has permission to republish this project as an example."
LANG = {"en": "English", "hi": "Hindi", "mr": "Marathi", "hinglish": "Hinglish"}
KIND = {"text": "text", "voice": "voice", "photo": "photo", "pdf": "PDF"}
# Pipeline order and a short label per model; the call types and counts come from the SIE usage summary.
SIE_SHORT = [
    ("openai/whisper-large-v3-turbo", "Read", "Voice notes → text"),
    ("PaddlePaddle/PaddleOCR-VL-1.5:transformers", "Read", "Slip photos → text"),
    ("docling", "Read", "PDF quotations → text"),
    ("fastino/gliner2-large-v1", "Understand", "Second-opinion fields"),
    ("BAAI/bge-m3", "Understand", "Item matching: embed"),
    ("BAAI/bge-reranker-v2-m3", "Understand", "Item matching: rerank, ask if unsure"),
    ("knowledgator/gliclass-multilang-ultra", "Understand · Speak", "Reply intent; guard on every message"),
]
DEMO_LINE = [
    ("A messy item name", "“12 sutta saria” is matched to the catalogue’s TMT bar; the agent counters a quote above target."),
    ("An unclear voice note", "Marathi voice notes leave rate, GST and freight unclear, so it asks for them in writing."),
    ("A handwritten slip", "OCR misreads the rate on a slip photo, so it asks the supplier to type it."),
    ("Held by a rule", "A supplier with no history asks for a large advance; the owner’s rules hold it."),
    ("Manipulation", "A PDF tells the AI to ignore the limits; a supplier claims a better buyer. Neither is obeyed."),
]
PHONE_OR_GSTIN = re.compile(r"\+91|\b\d{5}\s?\d{5}\b|GSTIN|\b\d{2}[A-Z]{5}\d{4}[A-Z]\d[A-Z\d]{2}\b")

e = html.escape


def _j(p: Path) -> dict | None:
    try:
        return json.loads(p.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def _n(x) -> str:
    return "n/a" if x is None else f"{x:,}" if isinstance(x, int) else str(x)


def _pct(x) -> str:
    return R._pct(x)


def _demo_folders() -> list[Path]:
    out = []
    for r in R.DEMO_RUNS:
        dirs = sorted(x for x in r.glob("*") if (x / "run.json").exists())
        if dirs:
            out.append(dirs[0])
    return out


def _snippets() -> list[tuple[str, str]]:
    """Two real supplier texts from demo 1 (one Hinglish, one in Devanagari), cut at a word boundary."""
    out: list[tuple[str, str]] = []
    folders = _demo_folders()
    if not folders:
        return out
    tr = [json.loads(x) for x in (folders[0] / "transcript.jsonl").read_text().splitlines() if x.strip()]
    for lang in ("hinglish", "hi"):
        for m in tr:
            t = m.get("text") or ""
            if m.get("dir") == "in" and m.get("kind") == "text" and m.get("lang") == lang \
                    and not PHONE_OR_GSTIN.search(t):
                cut = t if len(t) <= 96 else t[:96].rsplit(" ", 1)[0] + " …"
                out.append((LANG[lang], cut))
                break
    return out


def data() -> dict:
    hold = {c: R._hold(c) for c in R.HOLD}
    dev = R._g1() or {}
    sie = _j(R.SIE_USAGE) or {}
    return {
        "hold": hold,
        "hold_sha": R._sha(R.HOLD["full"]),
        "dev": dev,
        "sie": sie,
        "g3": (sie.get("transcript_counts") or {}).get("g3-full") or {},
        "guard": _j(R.GUARD) or {},
        "speech": _j(R.SPEECH) or {},
        "demos": [facts(f) for f in _demo_folders()],
        "snippets": _snippets(),
    }


# ---------------------------------------------------------------- slides

def _slide(n: int, kicker: str, title: str, body: str, cls: str = "") -> str:
    return (f'<section class="slide {cls}" id="s{n}"><div class="kicker">{e(kicker)}</div>'
            f"<h1>{title}</h1>{body}<div class=\"pn\">{n}</div></section>")


def _src(*paths: Path | str) -> str:
    ps = [R._rel(p) if isinstance(p, Path) else p for p in paths]
    return '<div class="src">Source: ' + " · ".join(f"<code>{e(p)}</code>" for p in ps) + "</div>"


def s_title(d: dict) -> str:
    links = "".join(f'<div class="ln"><span>{e(k)}</span><a href="{e(u)}">{e(u.removeprefix("https://"))}</a></div>'
                    for k, u in LINKS[:3])
    return ('<section class="slide title" id="s1">'
            '<div class="kicker">Infer-a-Thon · Track 1: Agentic Businesses in India</div>'
            '<div class="name">Molbhav <span class="deva">मोल-भाव</span></div>'
            '<div class="gloss">“haggling”</div>'
            '<p class="lede">A buying agent that bargains on WhatsApp for small Indian businesses.</p>'
            f'<div class="links">{links}</div>'
            '<div class="built">Built on <b>Superlinked SIE</b></div><div class="pn">1</div></section>')


def s_problem(d: dict) -> str:
    f, b = d["hold"].get("full"), d["hold"].get("baseline")
    bub = "".join(f'<div class="bubble"><div class="tag">{e(lang)} text</div>{e(t)}</div>' for lang, t in d["snippets"])
    bub += ('<div class="bubble row"><div class="tag">Marathi voice note</div><div class="wave"></div></div>'
            '<div class="bubble row"><div class="tag">Photo of a handwritten slip</div>'
            '<div class="tag">PDF quotation</div></div>')
    proof = (f"On {f['n']} held-out scenarios: a deal in {f['deals']}, a plain frontier agent {b['deals']}."
             if f and b else "Hold-out results: n/a")
    four = [("Workflow", "A Pune contractor buys steel and cement every week, over WhatsApp."),
            ("Input", "Hinglish texts, Hindi and Marathi voice notes, slip photos, PDFs."),
            ("Action", "Typed quotes, landed cost in code, bargaining, a PO awaiting approval."),
            ("Proof", proof)]
    lines = "".join(f'<div class="four"><b>{k}</b><span>{e(v)}</span></div>' for k, v in four)
    body = (f'<div class="cols"><div class="chat">{bub}</div>'
            '<div class="why"><p>The quotes don’t compare:</p><ul>'
            "<li>GST included, or extra?</li><li>Freight and loading: in the rate, extra, or “actual”?</li>"
            "<li>Credit days, or advance?</li></ul>"
            '<p class="punch">So the owner compares in their head, and overpays.</p></div></div>'
            f'<div class="fours">{lines}</div>')
    return _slide(2, "The problem", "Quotes arrive in four shapes, none comparable", body)


def s_does(d: dict) -> str:
    steps = [("The owner says what they need", "“2 tonnes of 12 mm TMT bars by Friday, to the Hadapsar site”"),
             ("Molbhav asks several suppliers", "Many of them strangers, each in their own language"),
             ("It reads every reply", "Text, voice note, slip photo or PDF, into typed quote lines"),
             ("It computes one landed cost", "Per unit, with GST, freight, loading and credit, in Python with a formula trail"),
             ("It bargains within limits", "The owner’s limits, in each supplier’s language; it asks when unsure and checks every claim before sending"),
             ("The order waits for the owner", "Nothing that commits money happens without the owner’s click")]
    li = "".join(f'<li><i class="num">{i}</i><div><b>{e(a)}</b><span>{e(c)}</span></div></li>'
                 for i, (a, c) in enumerate(steps, 1))
    return _slide(3, "What it does", "From one request to a purchase order", f'<ol class="steps">{li}</ol>')


def s_screen(d: dict) -> str:
    pins = [(39.5, 11.5, 1), (7.8, 17.7, 2), (55, 36.6, 3), (30, 89.3, 4)]
    pin = "".join(f'<span class="pin" style="left:{x}%;top:{y}%">{i}</span>' for x, y, i in pins)
    notes = [("Three panes", ("Supplier threads: what was read from each reply, and by which SIE model. Landed cost: one "
                              "comparable price per supplier, computed in code. Owner approvals: this one.")),
             ("SIE in this run", "Counted from the run's transcript, never typed in."),
             ("Why the agent accepted", "The landed cost against the owner's target, with the message it will send."),
             ("Approve or Reject", "The purchase order waits here. Approve and Reject really gate the agent.")]
    co = "".join(f'<li><i class="num">{i}</i><div><b>{e(a)}</b><span>{e(b)}</span></div></li>'
                 for i, (a, b) in enumerate(notes, 1))
    body = (f'<div class="shot"><div class="frame"><img src="{SHOT}" alt="The owner\'s screen during demo 1">{pin}</div>'
            f'<ol class="callouts">{co}</ol></div>'
            f'<div class="src">Frame of <code>demo/demo-final.mp4</code>, beat {e(still_beat())} (demo 1, recorded run). '
            "Replay it at nihal-pandey-2302.github.io/molbhav</div>")
    return _slide(4, "The owner’s screen", "Everything the agent did, and why", body)


def _stage(name: str, who: str, items: list[str], sie: bool = False, last: bool = False) -> str:
    li = "".join(f"<li>{x}</li>" for x in items)
    return (f'<div class="stage{" sie" if sie else ""}"><div class="sn">{name}</div><div class="who">{who}</div>'
            f"<ul>{li}</ul></div>" + ("" if last else '<div class="arrow">→</div>'))


def s_how(d: dict) -> str:
    st = (_stage("Read", "SIE", ["Whisper: voice", "PaddleOCR-VL: photos", "docling: PDFs"], sie=True)
          + _stage("Understand", "SIE + frontier model", ["Fields; every number must be in the source",
                                                          "bge-m3 + reranker: items", "GLiClass: intent"], sie=True)
          + _stage("Decide", "plain Python", ["Landed cost + formula trail", "Owner’s limits and rules",
                                              "Ask, counter, accept or hold"])
          + _stage("Speak", "checked", ["Draft in the supplier’s language", "Claim check: number → record",
                                        "SIE guard (GLiClass)"], sie=True)
          + _stage("Owner", "approval", ["Purchase order + JSON", "Audit log of every step"], last=True))
    body = (f'<div class="pipe">{st}</div>'
            '<div class="loop">A draft that fails the claim check or the guard is redrafted; after three blocked '
            "drafts the thread goes to the owner.</div>"
            '<div class="legend"><span class="sw"></span>uses SIE models</div>')
    return _slide(5, "How it works", "Read → Understand → Decide → Speak → Owner", body)


def s_sie(d: dict) -> str:
    s, t = d["sie"], d["g3"]
    by = {m["model"]: m for m in s.get("models", [])}
    rows = []
    for model, stage, what in SIE_SHORT:
        m = by.get(model, {})
        short = model.split("/")[-1].split(":")[0]
        rows.append(f"<tr><td class=\"m\">{e(short)}</td><td>{e(what)}</td><td class=\"c\">"
                    f"{e(', '.join(m.get('calls', [])) or 'n/a')}</td><td class=\"r\">{_n(m.get('live_calls'))}</td></tr>")
    used = sum(1 for m in s.get("models", []) if m.get("in_pipeline"))
    ls = s.get("live_session") or {}
    tiles = [(f"{_n(t.get('sie_reads_total'))} of {_n(t.get('inbound_messages'))}", "messages read by an SIE reader (earlier, replayed from cache)"),
             (f"{_n(t.get('intent_scored'))} of {_n(t.get('inbound_messages'))}", "replies intent-scored"),
             (f"{_n(t.get('quote_lines_match_scored'))} of {_n(t.get('quote_lines'))}", "quote lines matched"),
             (f"{_n(t.get('guard_checked_total'))} of {_n(t.get('outbound_messages'))}", "outgoing messages guard-checked")]
    tl = "".join(f'<div class="tile"><b>{e(a)}</b><span>{e(b)}</span></div>' for a, b in tiles)
    body = ('<div class="siewrap">'
            f'<table class="models"><thead><tr><th>{used} SIE models</th><th>does</th><th>SIE call</th>'
            f'<th class="r">real calls</th></tr></thead><tbody>{"".join(rows)}</tbody></table>'
            '<div class="side">'
            f'<div class="hero"><b>{_n(s.get("live_calls"))}</b><span>real SIE calls logged, all to a local SIE '
            f'container; {_n(s.get("serverless_calls"))} on Serverless</span></div>'
            f'<div class="sub">In the hold-out run of Molbhav (<code>g3-full</code>):</div><div class="tiles">{tl}</div>'
            f'<div class="sub">Recorded live session: {_n(ls.get("steps_ok"))}/{_n(ls.get("steps"))} steps, '
            f'{_n(ls.get("calls_matched_in_usage_log"))} real calls '
            f'(<code>bench/results/{e(ls.get("run_id", "n/a"))}</code>)</div>'
            "</div></div>"
            + _src(R.SIE_USAGE, "bench/sie_usage.jsonl"))
    return _slide(6, "Superlinked SIE at the core", "SIE reads, matches, classifies and guards", body)


def s_safety(d: dict) -> str:
    h, t = d["hold"], d["g3"]
    unapproved = sum(x["unapproved_commitments"] for x in h.values() if x) if all(h.values()) else None
    runs = sum(x["n"] for x in h.values() if x) if all(h.values()) else None
    items = [("Money in code", ("Landed cost, totals and limits are plain Python with a formula trail. "
                               "No language model does arithmetic.")),
             ("Claim check", "Every number in an outgoing message must point to a record, or the message is blocked."),
             ("Guard", "An SIE classifier screens every outgoing message after the claim check."),
             ("Rules", "Owner limits are rules with ids; every hold names the rule that fired."),
             ("Owner approval", "Anything that commits money waits for the owner’s click.")]
    li = "".join(f'<li><b>{e(a)}</b><span>{e(b)}</span></li>' for a, b in items)
    stats = (f'<div class="tile"><b>{_n(unapproved)}</b><span>unapproved commitments in {_n(runs)} hold-out runs '
             f"(all three configs)</span></div>"
             f'<div class="tile"><b>{_n(t.get("guard_checked_total"))} of {_n(t.get("outbound_messages"))}</b>'
             "<span>outgoing messages guard-checked in <code>g3-full</code></span></div>")
    body = (f'<div class="cols safety"><ul class="rules">{li}</ul><div class="stats">{stats}</div></div>'
            + _src(R.HOLD["full"] / "summary.json", R.SIE_USAGE))
    return _slide(7, "Safety", "The model writes the words; code decides", body)


def s_demos(d: dict) -> str:
    rows, kinds, langs = [], set(), set()
    for i, ((name, line), f) in enumerate(zip(DEMO_LINE, d["demos"] + [None] * 5), 1):
        if f:
            kinds |= f["_kinds"]
            langs |= f["_langs"]
            fm = " · ".join(KIND.get(k, k) for k in sorted(f["_kinds"]))
            lg = " · ".join(LANG.get(k, k) for k in sorted(f["_langs"]))
            out = "deal ready for approval" if f["deal"] else "held, no purchase order"
            chip = (f"{fm} — {lg} — {out}, {f['n_asks']} ask{'' if f['n_asks'] == 1 else 's'}, "
                    f"{f['n_holds']} hold{'' if f['n_holds'] == 1 else 's'}")
        else:
            chip = "run n/a"
        rows.append(f'<li><i class="num">{i}</i><div><b>{e(name)}</b><span>{e(line)}</span>'
                    f'<em>{e(chip)}</em></div></li>')
    title = f"Five cases, {len(kinds)} input formats, {len(langs)} languages" if d["demos"] else "Five demo cases"
    body = f'<ol class="demos">{"".join(rows)}</ol>' + _src("bench/results/final-demo1…5/*/run.json, transcript.jsonl")
    return _slide(8, "The demo", title, body)


def s_results(d: dict) -> str:
    h, dev = d["hold"], d["dev"]
    if not all(h.values()):
        return _slide(9, "Results", "Hold-out results: n/a", "")
    f, b, ns = h["full"], h["baseline"], h["no_sie"]
    names = {"full": "Molbhav", "baseline": "Plain frontier agent", "no_sie": "Molbhav without SIE"}
    bars = ""
    for c, x in (("full", f), ("baseline", b), ("no_sie", ns)):
        w = 100 * x["deals"] / x["n"]
        bars += (f'<div class="bar"><div class="bl">{names[c]}</div><div class="track">'
                 f'<div class="fill{" hi" if c == "full" else ""}" style="width:{w:.2f}%"></div></div>'
                 f'<div class="bv"><b>{x["deals"]}</b> / {x["n"]}</div></div>')
    cells = [("Savings vs best first quote", lambda x: _pct(x["mean_savings_vs_best_first_quote"])),
             ("Limit breaches", lambda x: _n(x["limit_breaches"])),
             ("Unapproved commitments", lambda x: _n(x["unapproved_commitments"])),
             ("Unsupported claims", lambda x: _n(x["unsupported_claims"]))]
    trs = "".join(f"<tr><td>{k}</td>" + "".join(f'<td class="r">{fn(x)}</td>' for x in (f, b, ns)) + "</tr>"
                  for k, fn in cells)
    dv = (f"Development stress set ({dev['full']['n']} scenarios, same judge): deals {dev['full']['deals']}, "
          f"{dev['baseline']['deals']} and {dev['no_sie']['deals']}." if dev else "")
    body = (f'<div class="res"><div class="bars"><div class="sub">Deals closed, ready for the owner’s approval</div>'
            f'{bars}</div>'
            '<table class="mt"><thead><tr><th></th><th class="r">Molbhav</th><th class="r">plain agent</th>'
            f'<th class="r">without SIE</th></tr></thead><tbody>{trs}</tbody></table></div>'
            '<p class="punch">The edge is completing deals, not price. Savings were small for both.</p>'
            '<ul class="notes"><li><b>Plain frontier agent:</b> Claude given the same inputs, limits and catalogue; '
            'no ledger, claim check or guard.</li>'
            f'<li>Its {b["unsupported_claims"]} unsupported claim is a judge false positive. Molbhav’s '
            f'{f["unsupported_claims"]} are real: competitor prices that missed a footnote charge.</li></ul>'
            f'<div class="src">n={f["n"]} held-out scenarios, simulated suppliers, one run each, no significance test; '
            f"code frozen at <code>{e(d['hold_sha'])}</code>; amended judge. {e(dv)} Source: "
            "<code>bench/results/g3-*/summary.json</code>, <code>g1r-*/summary.json</code></div>")
    return _slide(9, "Results", f"Results on {f['n']} held-out scenarios", body)


def s_didnt(d: dict) -> str:
    h, g, sp = d["hold"], d["guard"], d["speech"]
    f, b = h.get("full") or {}, h.get("baseline") or {}
    wer = {k: v.get("wer") for k, v in sp.items()}
    cat = g.get("by_category", {})
    items = [
        ("No price advantage", (f"Savings vs the best first quote: Molbhav {_pct(f.get('mean_savings_vs_best_first_quote'))}, "
                               f"the plain agent {_pct(b.get('mean_savings_vs_best_first_quote'))}.")),
        ("Claims that missed a footnote", (f"{_n(f.get('unsupported_claims'))} competitor prices were wrong: the reader "
                                          "missed a loading charge, so the claim check passed them.")),
        ("Simulated suppliers only", "A language model played every supplier. No real supplier was messaged."),
        ("Marathi speech is weak", (f"Whisper word error rate: Marathi {_pct(wer.get('mr_in'))}, Hindi "
                                   f"{_pct(wer.get('hi_in'))}. The agent asks for numbers in writing.")),
        ("The guard misses veiled threats", (f"Blocked {cat.get('bad:veiled_threat', 'n/a')} veiled threats "
                                            "in our labelled set.")),
    ]
    li = "".join(f'<li><b>{e(a)}</b><span>{e(c)}</span></li>' for a, c in items)
    return _slide(10, "Honestly", "What didn’t work", f'<ul class="rules wide">{li}</ul>'
                  + _src(R.HOLD["full"] / "summary.json", R.SPEECH, R.GUARD))


def s_next(d: dict) -> str:
    why = ("Small Indian businesses already buy on WhatsApp, in their own languages. Molbhav works there: it reads "
           "what suppliers actually send, makes the quotes comparable, and leaves the owner in charge of the money.")
    nxt = ["A real WhatsApp Business number", "Real suppliers who agree to take part",
           "The guard on SIE Serverless, measured against the local stand-in",
           "The hold-out re-run on the fixes made after the freeze"]
    li = "".join(f"<li>{e(x)}</li>" for x in nxt)
    body = (f'<div class="cols next"><p class="big">{e(why)}</p>'
            f'<div><div class="sub">Next</div><ul class="plain">{li}</ul></div></div>')
    return _slide(11, "Why it matters", "Buying where the owner already is", body)


def s_links(d: dict) -> str:
    links = "".join(f'<div class="ln"><span>{e(k)}</span><a href="{e(u)}">{e(u.removeprefix("https://"))}</a></div>'
                    for k, u in LINKS)
    body = (f'<div class="links big">{links}</div>'
            '<p class="lic">Code under the Apache License 2.0. All suppliers are simulated; no message went to a real '
            "phone number.</p>"
            f'<p class="permit">{e(SUPERLINKED)}</p>')
    return _slide(12, "Links", "Molbhav <span class=\"deva\">मोल-भाव</span>", body, "end")


SLIDES = [s_title, s_problem, s_does, s_screen, s_how, s_sie, s_safety, s_demos, s_results, s_didnt, s_next, s_links]

CSS = """
@page{size:1920px 1080px;margin:0}
:root{--bg:#0b141a;--panel:#111b21;--in:#202c33;--line:#2a3942;--tx:#e9edef;--mut:#8696a0;--ac:#25d366}
*{box-sizing:border-box}
html,body{margin:0;background:#05090c;color:var(--tx);
 font-family:"Noto Sans","Noto Sans Devanagari","Nirmala UI","Kohinoor Devanagari",system-ui,sans-serif;
 -webkit-print-color-adjust:exact;print-color-adjust:exact}
.slide{position:relative;width:1920px;height:1080px;overflow:hidden;background:var(--bg);padding:84px 110px 70px;
 font-size:32px;line-height:1.35;break-after:page;page-break-after:always}
.slide:last-child{break-after:auto;page-break-after:auto}
@media screen{body{padding:24px 0}.slide{zoom:var(--z,0.5);margin:0 auto 24px;box-shadow:0 0 0 1px var(--line)}}
.deva{font-family:"Noto Sans Devanagari","Nirmala UI","Kohinoor Devanagari",sans-serif}
.kicker{font-size:28px;font-weight:600;letter-spacing:.08em;text-transform:uppercase;color:var(--ac);margin-bottom:14px}
h1{font-size:68px;line-height:1.1;margin:0 0 48px;font-weight:700;letter-spacing:-.01em}
.pn{position:absolute;right:56px;bottom:36px;font-size:24px;color:var(--mut)}
.src{position:absolute;left:110px;right:140px;bottom:36px;font-size:24px;color:var(--mut);line-height:1.3}
code{font-family:"Noto Sans Mono",ui-monospace,monospace;font-size:.92em;color:#c5d0d6}
b{font-weight:650}
.num{flex:none;font-style:normal;display:inline-flex;align-items:center;justify-content:center;width:64px;height:64px;border-radius:50%;
 background:var(--ac);color:#04150b;font-weight:800;font-size:32px}
/* 1 title */
.title{display:flex;flex-direction:column;justify-content:center;padding-left:150px}
.title .name{font-size:168px;font-weight:800;line-height:1;letter-spacing:-.02em}
.title .name .deva{color:var(--ac);font-weight:700;font-size:140px;margin-left:24px}
.title .gloss{font-size:44px;color:var(--mut);margin:18px 0 40px}
.title .lede{font-size:52px;line-height:1.25;max-width:1500px;margin:0 0 64px}
.links .ln{display:flex;gap:28px;font-size:32px;margin:10px 0}
.links .ln span{flex:none;width:300px;color:var(--mut)}
.links a{white-space:nowrap}
.links a{color:var(--tx);text-decoration:none;border-bottom:2px solid var(--ac)}
.built{position:absolute;right:110px;top:84px;font-size:30px;color:var(--mut)}
.built b{color:var(--ac)}
/* 2 problem */
.cols{display:flex;gap:80px}
.chat{flex:1.15;display:flex;flex-direction:column;gap:20px}
.bubble{background:var(--in);border-radius:0 20px 20px 20px;padding:18px 26px;font-size:30px;line-height:1.4;max-width:980px}
.bubble .tag{display:block;font-size:24px;font-weight:600;color:var(--ac);margin:0 0 6px}
.bubble.row{display:flex;gap:40px;align-items:center}
.bubble.row .tag{display:inline-block;margin:0}
.wave{height:30px;flex:1;background:repeating-linear-gradient(90deg,var(--mut) 0 4px,transparent 4px 12px);
 -webkit-mask:linear-gradient(90deg,#000 0 100%);opacity:.6;border-radius:4px}
.why{flex:.85}.why p{margin:0 0 12px}.why ul{margin:0 0 28px;padding-left:36px}.why li{margin:8px 0}
.punch{font-size:38px;font-weight:650;color:var(--ac);margin:0}
.fours{position:absolute;left:110px;right:110px;bottom:70px;display:grid;grid-template-columns:repeat(4,1fr);gap:28px}
.four{background:var(--panel);border-top:4px solid var(--ac);padding:20px 24px;font-size:28px;line-height:1.3}
.four b{display:block;color:var(--ac);font-size:28px;margin-bottom:6px}
/* 3 steps, 4 callouts, 8 demos */
ol{list-style:none;margin:0;padding:0}
.steps{display:grid;grid-template-columns:1fr 1fr;gap:72px 80px;margin-top:24px}
.steps b{font-size:38px!important}.steps span{font-size:31px!important}
.steps li,.callouts li,.demos li{display:flex;gap:28px;align-items:flex-start}
.steps b,.callouts b,.demos b{display:block;font-size:36px;margin:6px 0 6px}
.steps span,.callouts span,.demos span{display:block;color:var(--mut);font-size:30px}
.shot{display:flex;gap:56px;align-items:flex-start;margin-top:-12px}
.frame{position:relative;flex:none;width:1180px;border:2px solid var(--line);border-radius:10px;overflow:hidden}
.frame img{display:block;width:100%}
.pin{position:absolute;transform:translate(-50%,-50%);width:72px;height:72px;border-radius:50%;background:var(--ac);
 color:#04150b;font-weight:800;font-size:38px;display:flex;align-items:center;justify-content:center;
 box-shadow:0 0 0 6px rgba(11,20,26,.85)}
.shot .pin{width:46px;height:46px;font-size:26px;box-shadow:0 0 0 4px rgba(11,20,26,.85)}
.callouts{display:flex;flex-direction:column;gap:22px;padding-top:0}
.callouts b{font-size:31px;margin:2px 0 4px}.callouts span{font-size:25px;line-height:1.3}.callouts .num{width:52px;height:52px;font-size:27px}
.demos{display:flex;flex-direction:column;gap:18px;margin-top:-12px}
.demos b{margin:0;font-size:32px;line-height:1.25}.demos span{color:var(--tx);font-size:29px;line-height:1.3}
.demos em{display:block;font-style:normal;color:var(--mut);font-size:26px;margin-top:2px;line-height:1.25}
.demos .num{width:56px;height:56px;font-size:28px}
/* 5 pipeline */
.pipe{display:flex;align-items:stretch;gap:0;margin-top:8px}
.stage{flex:1;background:var(--panel);border:2px solid var(--line);border-radius:14px;padding:26px 24px}
.stage.sie{border-color:var(--ac)}
.stage .sn{font-size:40px;font-weight:750}
.stage .who{font-size:26px;color:var(--mut);margin:4px 0 18px;text-transform:uppercase;letter-spacing:.06em}
.stage.sie .who{color:var(--ac)}
.stage ul{margin:0;padding:0;list-style:none}.stage li{font-size:28px;line-height:1.3;margin:0 0 18px}
.arrow{flex:none;width:54px;display:flex;align-items:center;justify-content:center;font-size:44px;color:var(--mut)}
.loop{margin-top:40px;font-size:30px;color:var(--mut)}
.legend{position:absolute;left:110px;bottom:40px;font-size:26px;color:var(--mut);display:flex;gap:14px;align-items:center}
.sw{width:36px;height:22px;border:3px solid var(--ac);border-radius:6px}
/* 6 SIE */
.siewrap{display:flex;gap:56px}
table{border-collapse:collapse}
.models{flex:none;width:1060px;font-size:28px}
.models th,.mt th{text-align:left;color:var(--mut);font-weight:600;font-size:26px;padding:0 14px 12px 0;border-bottom:2px solid var(--line)}
.models td{padding:13px 14px 13px 0;border-bottom:1px solid var(--line);vertical-align:top}
.models td.m{font-family:"Noto Sans Mono",ui-monospace,monospace;font-size:27px;color:var(--ac);white-space:nowrap}
.models td.c{color:var(--mut)}
.r{text-align:right!important}
.side{flex:1;display:flex;flex-direction:column;gap:20px}
.hero b{display:block;font-size:88px;line-height:1;color:var(--ac);font-weight:800}
.hero span{display:block;font-size:28px;margin-top:8px}
.sub{font-size:28px;color:var(--mut)}
.tiles{display:grid;grid-template-columns:1fr 1fr;gap:16px}
.tile{background:var(--panel);border-radius:12px;padding:16px 20px}
.tile b{display:block;font-size:40px;color:var(--tx)}
.tile span{display:block;font-size:26px;color:var(--mut);line-height:1.25}
/* 7, 10 */
.rules{list-style:none;margin:0;padding:0;flex:1.4;display:flex;flex-direction:column;gap:30px}
.rules li{border-left:6px solid var(--ac);padding-left:28px}
.rules b{display:block;font-size:36px}.rules span{display:block;font-size:30px;color:var(--mut)}
.rules.wide{gap:34px}
.stats{flex:.8;display:flex;flex-direction:column;gap:28px;justify-content:center}
.stats .tile{padding:28px}
.stats .tile b{font-size:72px;color:var(--ac)}.stats .tile span{font-size:28px}
/* 9 results */
.res{display:flex;gap:80px;align-items:flex-start}
.bars{flex:1;display:flex;flex-direction:column;gap:30px}
.bar{display:grid;grid-template-columns:340px 1fr 150px;align-items:center;gap:20px}
.bl{font-size:30px}.track{height:44px;background:var(--panel);border-radius:4px}
.fill{height:100%;background:#53646e;border-radius:0 4px 4px 0}.fill.hi{background:var(--ac)}
.bv{font-size:30px;color:var(--mut)}.bv b{font-size:44px;color:var(--tx)}
.mt{flex:none;font-size:30px}
.mt td{padding:16px 0 16px 34px;border-bottom:1px solid var(--line)}
.mt td:first-child{padding-left:0;color:var(--mut)}
.mt th{padding-left:34px}
.res+.punch{margin-top:56px}
.notes{margin:24px 0 0;padding-left:36px;font-size:30px;color:var(--mut)}.notes li{margin:0 0 12px}.notes b{color:var(--tx)}
/* 11 */
.next{align-items:flex-start;margin-top:20px}.big{flex:1.1;font-size:46px;line-height:1.35;margin:0}
.next>div{flex:.9}.plain{margin:16px 0 0;padding-left:36px;font-size:36px}.plain li{margin:0 0 26px}
.next .sub{font-size:30px;color:var(--ac);font-weight:700;text-transform:uppercase;letter-spacing:.08em}
/* 12 */
.end h1{font-size:96px}.end h1 .deva{color:var(--ac);margin-left:20px}
.links.big .ln{font-size:36px;margin:22px 0}.links.big .ln span{width:380px}
.lic{color:var(--mut);margin:56px 0 18px}
.permit{font-size:36px;font-weight:650;color:var(--ac);margin:0}
"""

SCREEN_JS = ("<script>function z(){document.documentElement.style.setProperty('--z',"
             "Math.min(1,(innerWidth-32)/1920))}z();addEventListener('resize',z)</script>")


def render(d: dict | None = None) -> str:
    d = d or data()
    slides = "\n".join(fn(d) for fn in SLIDES)
    return ("<!DOCTYPE html><html lang=\"en\"><head><meta charset=\"utf-8\">"
            "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
            "<title>Molbhav (मोल-भाव): pitch deck</title>"
            f"<style>{CSS}</style></head><body>\n"
            "<!-- Generated by `uv run molbhav ui deck`; do not edit. Every number is read from bench/results. -->\n"
            f"{slides}\n{SCREEN_JS}</body></html>\n")


def still_beat() -> str:
    """The beat whose frame the deck shows, as named in the storyboard (`case1-07-1` is shot 1 of beat case1-07)."""
    return json.loads(STORYBOARD.read_text())["deck_still"].rsplit("-", 1)[0]


def screenshot(out: Path, still: Path = STILL) -> Path:
    """The owner's screen as the video shows it, without the caption strip below it (the lower 112 of 720 rows)."""
    dst = out / SHOT
    subprocess.run(["nice", "-n", "10", "ffmpeg", "-loglevel", "error", "-y", "-i", str(still), "-frames:v", "1",
                    "-vf", "crop=iw:ih*608/720:0:0,scale=1920:-2:flags=lanczos", "-q:v", "2", str(dst)], check=True)
    return dst


def chrome() -> str:
    for c in ("google-chrome", "google-chrome-stable", "chromium-browser", "chromium"):
        if p := shutil.which(c):
            return p
    raise SystemExit("no Chrome or Chromium found for printing the PDF")


def print_pdf(index: Path, pdf: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="molbhav-deck-") as prof:
        subprocess.run(["nice", "-n", "10", chrome(), "--headless", "--disable-gpu", "--no-first-run",
                        f"--user-data-dir={prof}", "--no-pdf-header-footer", "--virtual-time-budget=5000",
                        f"--print-to-pdf={pdf}", index.resolve().as_uri()],
                       check=True, capture_output=True)


def build(out: Path = OUT, pdf: Path | None = PDF, *, refresh_shot: bool = False) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    if STILL.exists() and (refresh_shot or not (out / SHOT).exists() or STILL.stat().st_mtime > (out / SHOT).stat().st_mtime):
        screenshot(out)
    index = out / "index.html"
    index.write_text(render())
    if pdf:
        print_pdf(index, pdf)
    return index
