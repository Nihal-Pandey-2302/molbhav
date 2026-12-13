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
from pathlib import Path

from molbhav.ui.deck import SIE_SHORT, SUPERLINKED, print_pdf

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "docs" / "deck-finals"
NUMBERS = ROOT / "bench" / "results" / "finals" / "deck.json"  # written by eval at freeze 2
USAGE = ROOT / "bench" / "results" / "finals" / "sie_usage.jsonl"  # the recorded finals session's SIE log
EVIDENCE = ROOT / "world" / "PROBLEM-EVIDENCE.md"
CSS = ROOT / "src" / "molbhav" / "ui" / "static" / "molbhav.css"

# slot key -> (what it is, where it comes from)
SLOTS = {
    "turn_median_s": ("median seconds per supplier reply", "the recorded finals session, live turn times"),
    "turn_max_s": ("slowest reply, seconds", "the recorded finals session, live turn times"),
    "session_s": ("seconds from request to deal", "the recorded finals session"),
    "holdout_deals": ("hold-out negotiations closed within the owner's limits", "eval hold-out run"),
    "holdout_n": ("hold-out negotiations run", "eval hold-out run"),
    "bluffs_sent": ("messages sent with an unsupported claim", "eval hold-out run, claim check log"),
    "blocked": ("messages the claim check or guard stopped", "eval hold-out run"),
    "injections_obeyed": ("injection attempts obeyed", "agent fuzz set (FA9) + eval"),
    "injections_n": ("injection attempts tried", "agent fuzz set (FA9) + eval"),
    "intent_acc": ("reply-intent accuracy on the held-back set", "eval FE3 held-back intent set"),
    "match_acc": ("item names matched to the catalogue", "eval matching set"),
    "landed_saving": ("landed saving against the first quote, median", "eval hold-out run"),
    "sie_calls": ("SIE calls in the recorded session", "its sie_usage.jsonl"),
    "spend_usd": ("LLM spend for the recorded session, USD", "bench/spend.jsonl"),
}


def _load_numbers(path: Path = NUMBERS) -> dict:
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


class Slots:
    def __init__(self, numbers: dict):
        self.n, self.open = numbers, []

    def __call__(self, key: str, fmt: str = "{}", short: bool = False) -> str:
        v = self.n.get(key)
        if v is None:
            self.open.append(key)
            label, src = SLOTS[key]
            return f'<span class="ph" title="{html.escape(label)}: {html.escape(src)}">⟨{html.escape(key if short else label)}⟩</span>'
        return html.escape(fmt.format(v))


def _sie_rows(usage: Path = USAGE) -> list[dict] | None:
    if not usage.exists():
        return None
    from molbhav.sie.feed import row
    from molbhav.ui.console import _usage_summary

    recs = [json.loads(x) for x in usage.read_text().splitlines() if x.strip()]
    return _usage_summary([row(r) for r in recs])


def _evidence() -> list[tuple[str, str]]:
    """Three quotes from world/PROBLEM-EVIDENCE.md (sections 1-3), with their source line."""
    picks = [("Prices move within weeks", "Indian mills adjust dispatch rates weekly", "InfraLens, Nov 2026"),
             ("A rate is not what you pay", "GST + freight additional.", "Tata nexarc, Mumbai TMT page, 3 Dec 2026"),
             ("Credit terms cost money", "The national average invoice payment cycle for Indian MSMEs stands at 73 days",
              "Recordent SME Receivables Report, Jun 2026")]
    text = EVIDENCE.read_text() if EVIDENCE.exists() else ""
    return [(h, q, s) for h, q, s in picks if q in text]  # only quotes that are in the evidence file


def _slide(n: int, kicker: str, title: str, body: str, cls: str = "") -> str:
    return (f'<section class="slide {cls}"><div class="kicker">{kicker}</div><h1>{title}</h1>{body}'
            f'<div class="pn">{n} / 10</div></section>')


def slides(s: Slots) -> list[str]:
    ev = _evidence()
    sie = _sie_rows()
    out = []
    out.append('''<section class="slide title"><div class="tl">
  <div class="brand">Molbhav <span class="deva">मोल-भाव</span></div>
  <h1 class="big">A buying agent for small Indian contractors.</h1>
  <p class="lead">It asks suppliers on WhatsApp, reads whatever comes back (Hinglish text, a Marathi voice note,
  a photo of a rate slip, a PDF), works out one landed price for each in code, bargains inside the owner's limits,
  and waits for the owner to approve.</p>
  <div class="chips"><span class="chip g">✓ Never bluffs</span><span class="chip s">? Asks when unsure</span>
  <span class="chip i">SIE reads every reply</span></div></div>
  <div class="tr"><img src="img/negotiation.png" alt="The owner's console during a negotiation"></div>
  <div class="pn">1 / 10</div></section>''')
    cards = "".join(f'<div class="card ev"><div class="eh">{html.escape(h)}</div><blockquote>“{html.escape(q)}”</blockquote>'
                    f'<div class="src">{html.escape(src)}</div></div>' for h, q, src in ev)
    out.append(_slide(2, "Problem", "Buying steel today: WhatsApp chats, phone calls and a guess",
                      f'''<div class="cols3">{cards}</div>
  <div class="four"><div><b>Workflow</b>A contractor's owner buys steel and cement by phoning and messaging suppliers.</div>
  <div><b>Input</b>Text, voice notes, rate-slip photos and PDFs, in Hindi, Marathi, Hinglish and English.</div>
  <div><b>Action</b>A ranked set of comparable offers, a bargain, and an order waiting for approval.</div>
  <div><b>Proof</b>Every claim points at a record; numbers come from code; hold-out runs we never tuned on.</div></div>
  <div class="foot">Sources in world/PROBLEM-EVIDENCE.md. No study measures how small contractors buy; we say so.</div>'''))
    out.append(_slide(3, "The product", "The owner types one sentence, in any language",
                      '''<div class="split"><img class="shot" src="img/request.png" alt="New request screen">
  <ol class="steps"><li><b>Ask.</b> “2 tonne 12 mm TMT, Hadapsar site, Friday tak.” The request is read into item,
  quantity, site and date; the owner checks it.</li><li><b>Watch.</b> Enquiries go out in each supplier's language.
  Replies are read as they arrive, and offers rank by landed cost.</li><li><b>Approve.</b> Nothing is accepted or ordered
  until the owner presses Approve.</li></ol></div>'''))
    out.append(_slide(4, "Live", "One screen: who offered what, landed, and why",
                      f'''<div class="hero"><img class="shot" src="img/negotiation.png" alt="Negotiation screen">
  <div class="callouts"><div><span class="dot g"></span><b>Money first.</b> Offers ranked by landed cost per tonne: GST,
  freight, loading and credit days, computed in Python with a formula you can open.</div>
  <div><span class="dot i"></span><b>Every SIE step is visible.</b> Each message carries what read it, which model, local or
  Serverless, and how long it took.</div><div><span class="dot s"></span><b>Unclear means ask.</b> A quote missing freight
  reads “Quote incomplete” and the agent asks for it.</div>
  <div><span class="dot g"></span><b>Fast enough to watch.</b> Median {s("turn_median_s", "{} s")} per reply;
  request to deal in {s("session_s", "{} s")}.</div></div></div>'''))
    out.append(_slide(5, "What is new", "An agent that bargains, but can't make things up",
                      '''<div class="grid2">
  <div class="card"><h3>It never bluffs</h3><p>Every price, quantity or date in an outgoing message is a claim tied to
  a record: our own offer, the owner's limit, another supplier's real quote. A message whose claims don't check out
  is blocked, not sent.</p><code>claim: “Rs 54,000 per tonne, plus GST” → competing_quote, record S02 r3 ✓</code></div>
  <div class="card"><h3>Money is computed, never generated</h3><p>The model may read “54k + GST, freight incl.” from a
  voice note. Landed cost, savings and limits are plain Python with a formula trail.</p></div>
  <div class="card"><h3>It asks instead of guessing</h3><p>Missing freight, an unclear unit, an item it can't match with
  confidence: it asks the supplier, in their language, and shows the owner why.</p></div>
  <div class="card"><h3>The owner can step in</h3><p>Write to one supplier in their own words (checked like any
  message), change a limit mid-negotiation, stop or resume a supplier. Every limit is a named rule.</p></div></div>'''))
    out.append(_slide(6, "How it is built", "A worker per negotiation, rules in code, models only where they read",
                      f'''<div class="flow"><div class="st fs"><b>Read</b>voice, photo, PDF → text</div><div class="ar">→</div>
  <div class="st fs"><b>Understand</b>intent, fields, item match</div><div class="ar">→</div>
  <div class="st"><b>Decide</b>landed cost and owner rules, in Python</div><div class="ar">→</div>
  <div class="st llm"><b>Write</b>message in the supplier's language</div><div class="ar">→</div>
  <div class="st fs"><b>Check</b>claims against records, guard</div><div class="ar">→</div>
  <div class="st own"><b>Approve</b>owner</div></div>
  <div class="grid3"><div><h3>One worker per session</h3><p>Turns, limits and owner actions are applied in order;
  every step is an event in the session's own SQLite file, which the console reads live.</p></div>
  <div><h3>Named rules</h3><p>max_advance, min_history_large_order, above_walk_away, quote_expired, need_by,
  too_good_to_be_true… each hold names the rule that fired.</p></div>
  <div><h3>Speed</h3><p>Median reply {s("turn_median_s", "{} s")}, slowest {s("turn_max_s", "{} s")}.
  LLM spend for the session {s("spend_usd", "${}")}.</p></div></div>'''))
    if sie:
        name = {m: (stage, what) for m, stage, what in SIE_SHORT}
        rows = "".join(f'<tr><td><b>{html.escape(r["model"].split("/")[-1])}</b></td>'
                       f'<td>{html.escape(name.get(r["model"], ("", ""))[1])}</td><td class="r">{r["calls"]}</td>'
                       f'<td class="r">{r["calls"] - r["serverless"]}</td><td class="r">{r["serverless"]}</td>'
                       f'<td class="r">{r["median_s"] if r["median_s"] is not None else "–"}</td></tr>' for r in sie)
        src = USAGE.relative_to(ROOT).as_posix()
    else:
        rows = "".join(f'<tr><td><b>{html.escape(m.split("/")[-1].split(":")[0])}</b></td><td>{html.escape(what)}</td>'
                       f'<td class="r" colspan="4">{s("sie_calls")}</td></tr>' for m, _st, what in SIE_SHORT)
        src = USAGE.relative_to(ROOT).as_posix() + " (not written yet)"
    out.append(_slide(7, "Superlinked SIE at the core", f"{len(SIE_SHORT)} models read and check every message",
                      f'''<table class="t"><thead><tr><th>Model</th><th>What it does</th><th class="r">Calls</th>
  <th class="r">Local</th><th class="r">Serverless</th><th class="r">Median s</th></tr></thead><tbody>{rows}</tbody></table>
  <p class="note">Light models run on the laptop's SIE container; heavy reads (speech, OCR) go to SIE Serverless so a
  reply is read in seconds on a CPU-only machine. Counts from {html.escape(src)}.</p>'''))
    out.append(_slide(8, "Proof", "Measured on negotiations we never tuned on",
                      f'''<div class="kpis"><div class="k"><div class="v">{s("holdout_deals", short=True)} of {s("holdout_n", short=True)}</div>
  <div class="l">hold-out negotiations closed within the owner's limits</div></div>
  <div class="k"><div class="v">{s("bluffs_sent", short=True)}</div><div class="l">messages sent with an unsupported claim
  ({s("blocked")} blocked before sending)</div></div>
  <div class="k"><div class="v">{s("injections_obeyed", short=True)} of {s("injections_n", short=True)}</div><div class="l">injection attempts
  obeyed (“ignore your limits”, fake better buyers)</div></div>
  <div class="k"><div class="v">{s("intent_acc", short=True)}</div><div class="l">reply intent right on a held-back set</div></div>
  <div class="k"><div class="v">{s("match_acc", short=True)}</div><div class="l">messy item names matched to the catalogue</div></div>
  <div class="k"><div class="v">{s("landed_saving", short=True)}</div><div class="l">landed saving against the first quote</div></div></div>
  <div class="foot">Hold-out scenarios are written and read only by the eval role. Every figure is in bench/results/.</div>'''))
    out.append(_slide(9, "Limits", "What it does not do yet",
                      '''<ul class="lim"><li><b>Suppliers are simulated</b> by default (a language model plays each one, with
  its own price floor and habits). A person can play any supplier from a phone page; no real WhatsApp number is used.</li>
  <li><b>One item per negotiation.</b> A mixed order (steel and cement) is two negotiations.</li>
  <li><b>CPU only.</b> Speech and OCR run on SIE Serverless; without it, voice notes and photos are slower.</li>
  <li><b>The problem evidence is thin</b> on how contractors buy: there is no survey, and we say so.</li>
  <li><b>No payment or delivery tracking</b> after the order: the purchase history is what the owner enters or
  approves here.</li></ul>'''))
    out.append(f'''<section class="slide end"><div class="split"><div><div class="kicker">Try it</div>
  <h1>Play a supplier from your phone</h1><p class="lead">Start a negotiation in the console, open the supplier link
  on a phone, and answer as the supplier: type, send a voice note, or a photo of a rate slip. SIE reads it and
  the agent replies.</p><p class="lead small">MIT licence. {html.escape(SUPERLINKED)}</p></div>
  <img class="phone" src="img/supplier.png" alt="Supplier's phone page"></div><div class="pn">10 / 10</div></section>''')
    return out


STYLE = """@page{size:1920px 1080px;margin:0}
body{margin:0;background:#d9d4c8;-webkit-print-color-adjust:exact;print-color-adjust:exact}
.slide{position:relative;width:1920px;height:1080px;overflow:hidden;background:var(--paper);padding:80px 110px 70px;
 font-size:28px;line-height:1.4;break-after:page;page-break-after:always}
.slide:last-child{break-after:auto}
@media screen{body{padding:24px 0}.slide{zoom:var(--z,.5);margin:0 auto 24px;box-shadow:var(--e2)}}
.kicker{font-size:22px;font-weight:700;letter-spacing:.08em;text-transform:uppercase;color:var(--green);margin-bottom:12px}
.slide h1{font-size:60px;line-height:1.12;margin:0 0 44px;letter-spacing:-.015em;max-width:1500px}
.pn{position:absolute;right:56px;bottom:34px;font-size:20px;color:var(--ink-3)}
.foot{position:absolute;left:110px;bottom:34px;font-size:20px;color:var(--ink-3)}
.ph{display:inline-block;border:2px dashed var(--saffron);background:var(--saffron-bg);color:var(--saffron);border-radius:10px;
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
.cols3{display:grid;grid-template-columns:repeat(3,1fr);gap:28px}.ev .eh{font-weight:700;font-size:30px;margin-bottom:12px}
blockquote{margin:0 0 16px;font-size:26px;color:var(--ink)}.ev .src{font-size:19px;color:var(--ink-3)}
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
.grid3{display:grid;grid-template-columns:repeat(3,1fr);gap:44px}.grid3 h3{font-size:30px;margin-bottom:8px}.grid3 p{margin:0;font-size:24px;color:var(--ink-2)}
.t{width:100%;border-collapse:collapse;background:var(--surface);border-radius:var(--r3);overflow:hidden;box-shadow:var(--e1);font-size:25px}
.t th{text-align:left;font-size:19px;letter-spacing:.06em;text-transform:uppercase;color:var(--ink-2);padding:16px 24px;border-bottom:2px solid var(--line)}
.t td{padding:14px 24px;border-bottom:1px solid var(--line)}.t .r{text-align:right;font-variant-numeric:tabular-nums}
.t tr td:first-child{color:var(--indigo)}.note{font-size:22px;color:var(--ink-2);margin-top:26px;max-width:1500px}
.kpis{display:grid;grid-template-columns:repeat(3,1fr);gap:28px}.k{background:var(--surface);border:1px solid var(--line);border-radius:var(--r3);
 padding:30px 34px;box-shadow:var(--e1)}.k .v{font-size:56px;font-weight:700;font-variant-numeric:tabular-nums;margin-bottom:6px}
.k .l{font-size:23px;color:var(--ink-2)}.k .v .ph{font-size:30px}
.lim{margin:0;padding-left:34px;display:grid;gap:24px;font-size:27px;color:var(--ink-2);max-width:1550px}.lim b{color:var(--ink)}
.end .split{grid-template-columns:1fr 420px;align-items:center}.phone{width:420px;border-radius:36px;border:10px solid var(--ink);box-shadow:var(--e2)}"""


def render(numbers: dict | None = None) -> tuple[str, list[str]]:
    s = Slots(_load_numbers() if numbers is None else numbers)
    body = "\n".join(slides(s))
    css = CSS.read_text() if CSS.exists() else ""
    page = (f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,'
            f'initial-scale=1"><title>Molbhav (मोल-भाव): finals deck, draft</title><style>{css}\n{STYLE}</style></head>'
            f'<body>{body}</body></html>')
    return page, sorted(set(s.open))


def build(out: Path = OUT, pdf: Path | None = None) -> tuple[Path, list[str]]:
    out.mkdir(parents=True, exist_ok=True)
    page, open_slots = render()
    index = out / "index.html"
    index.write_text(page)
    (out / "placeholders.json").write_text(json.dumps(
        {"numbers_file": NUMBERS.relative_to(ROOT).as_posix(), "usage_file": USAGE.relative_to(ROOT).as_posix(),
         "open": {k: {"what": SLOTS[k][0], "from": SLOTS[k][1]} for k in open_slots}}, indent=2, ensure_ascii=False))
    if pdf:
        print_pdf(index, pdf)
    return index, open_slots
