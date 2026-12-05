#!/usr/bin/env python3
"""The video's pages that are not the owner's screen: the opening thread, the measured results, the closing card.

All three share one look with the owner's screen and the SIE terminal (`BASE_CSS`): the same dark palette, Noto
Sans with Noto Sans Devanagari, no text under 15 px, and one accent green. Each page fills the area between the
stage's header and its caption strip (see `stage.js`), and shows only things read from files:

- the opening thread is built from the committed demo inputs under `world/scenarios/demo*/inputs/` (a Hinglish
  text, a Marathi voice note with its real waveform and length, the photo of a handwritten slip, a PDF quotation
  with the text `pdftotext` reads from it) and the owner's request from the scenario file;
- the results page reads eval's hold-out summaries;
- the closing card takes its links from the deck.

Elements carry `data-anim` names; the recorder reveals them per frame through `__stage.anim(name, progress)`.

Preview one page as a still, everything shown: uv run python demo/pages.py intro|measured|outro --out /tmp/x.html
"""

from __future__ import annotations

import argparse
import html
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
WORLD = ROOT / "world"
e = html.escape

BASE_CSS = """
:root{--bg:#0b141a;--panel:#111b21;--in:#202c33;--out:#005c4b;--tx:#e9edef;--mut:#8696a0;--ok:#25d366;--warn:#e9b44c;--line:#222d34}
*{box-sizing:border-box}
html,body{margin:0;height:100%;background:var(--bg);color:var(--tx);font:17px/1.5 "Noto Sans","Noto Sans Devanagari",sans-serif;overflow:hidden}
#content{position:fixed;left:0;right:0;top:var(--stage-top,48px);bottom:var(--stage-bottom,112px);overflow:hidden}
.mono{font-family:"Noto Sans Mono","Noto Sans Devanagari",monospace}
"""


def _doc(css: str, body: str, js: str = "") -> str:
    return (f"<!doctype html><html lang=en><head><meta charset=utf-8><style>{BASE_CSS}{css}</style></head><body>"
            f"<div id=content>{body}</div><script>{js}</script></body></html>")


# ---------------------------------------------------------------- the opening thread

def _scenario(sid: str) -> dict:
    return json.loads((WORLD / "scenarios" / sid / "scenario.json").read_text())


def _reply(sid: str, msg_id: str) -> tuple[dict, Path]:
    r = next(x for x in _scenario(sid)["scripted_replies"] if x["msg_id"] == msg_id)
    return r, WORLD / "scenarios" / sid / r["file"]


def _clock(ts: str) -> str:
    return ts[11:16]


def peaks(audio: Path, n: int = 56) -> tuple[list[float], float]:
    """`n` peak levels (0..1) across an audio file, and its length in seconds, from the decoded samples."""
    import numpy as np

    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(audio), "-ac", "1", "-ar", "8000", "-f", "s16le", "-"],
                         capture_output=True, check=True).stdout
    x = np.abs(np.frombuffer(raw, dtype=np.int16).astype(np.float32))
    w = max(len(x) // n, 1)
    pk = [float(x[i * w:(i + 1) * w].max()) if len(x[i * w:(i + 1) * w]) else 0.0 for i in range(n)]
    top = max(pk) or 1.0
    return [p / top for p in pk], len(x) / 8000


def wave_svg(pk: list[float]) -> str:
    bars = "".join(f'<rect x="{i * 5 + 1}" y="{(36 - max(3, round(32 * p))) / 2}" width="3" '
                   f'height="{max(3, round(32 * p))}" rx="1.5" fill="#8696a0"/>' for i, p in enumerate(pk))
    return f'<svg viewBox="0 0 {len(pk) * 5} 36" preserveAspectRatio="none">{bars}</svg>'


def pdf_text(pdf: Path) -> list[str]:
    out = subprocess.run(["pdftotext", "-layout", str(pdf), "-"], capture_output=True, text=True, check=True).stdout
    return [" ".join(ln.split()) for ln in out.splitlines() if ln.strip()]


def pdf_info(pdf: Path) -> dict:
    out = subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True, check=True).stdout
    return {k.strip(): v.strip() for k, v in (ln.split(":", 1) for ln in out.splitlines() if ":" in ln)}


INTRO_CSS = """
#chat{position:absolute;left:300px;top:0;bottom:0;width:680px;display:flex;flex-direction:column;background:#0d181e;border-left:1px solid var(--line);border-right:1px solid var(--line)}
#chead{flex:none;height:46px;display:flex;align-items:center;gap:12px;padding:0 18px;background:var(--panel);border-bottom:1px solid var(--line)}
#chead .av{width:32px;height:32px;border-radius:50%;background:#2a3942;display:flex;align-items:center;justify-content:center;font-size:15px;font-weight:700;color:var(--mut)}
#chead b{font-size:17px}#chead span{font-size:15px;color:var(--mut)}
#thread{flex:1;min-height:0;overflow:hidden;padding:14px 18px 300px}
.m{max-width:86%;width:fit-content;background:var(--in);border-radius:10px;padding:8px 12px 6px;margin:0 0 10px}
.m.out{margin-left:auto;background:var(--out)}
.m .who{font-size:15px;font-weight:600;color:#9fc3d4;line-height:1.3;margin-bottom:2px}
.m .txt{font-size:17px;line-height:1.42}
.m .at{font-size:15px;color:var(--mut);text-align:right;line-height:1.2;margin-top:2px}.m.out .at{color:#9fd3c4}
.vn{display:flex;align-items:center;gap:12px;width:400px;padding:4px 0}
.vn i{flex:none;width:36px;height:36px;border-radius:50%;background:var(--ok);position:relative}
.vn i::after{content:"";position:absolute;left:14px;top:10px;border:8px solid transparent;border-left:12px solid var(--bg);border-right:0}
.vn svg{flex:1;height:36px}.vn span{font-size:15px;color:var(--mut)}
.ph{width:380px;height:170px;overflow:hidden;border-radius:6px;margin:8px 0 9px}.ph img{display:block;width:495px;margin:-74px 0 0 -52px}
.file{display:flex;align-items:center;gap:10px;background:#18242b;border-radius:6px;padding:8px 10px;margin-bottom:6px}
.file .ic{flex:none;width:34px;height:40px;border-radius:4px;background:#f15c6d;color:#111;font-size:15px;font-weight:700;display:flex;align-items:center;justify-content:center}
.file b{font-size:16px;display:block;line-height:1.25}.file span{font-size:15px;color:var(--mut)}
.doc{font-size:15px;line-height:1.4;color:#c6d0d6;white-space:pre-wrap;padding:2px 4px}
#promise{position:absolute;left:740px;right:56px;top:0;bottom:0;display:flex;flex-direction:column;justify-content:center}
#promise h1{margin:0;font-size:68px;line-height:1.05;font-weight:700;letter-spacing:-.01em}
#promise .gl{font-size:26px;color:var(--mut);margin:6px 0 26px}#promise .gl b{color:var(--tx);font-weight:500}
#promise ul{list-style:none;margin:0;padding:0}
#promise li{font-size:24px;line-height:1.3;padding:11px 0 11px 22px;border-left:3px solid var(--line)}
#promise li.key{border-left-color:var(--ok)}
"""


def intro_page() -> str:
    buyer = json.loads((WORLD / "buyer.json").read_text())
    sup = {s["supplier_id"]: s["name"] for s in json.loads((WORLD / "suppliers.json").read_text())}
    need = _scenario("demo1-hinglish-tmt-counter")["requirement"]["text"]
    r_text, f_text = _reply("demo1-hinglish-tmt-counter", "L01")
    r_voice, f_voice = _reply("demo2-marathi-voice-gst-unclear", "L17")
    r_photo, f_photo = _reply("demo3-slip-freight-extra", "L15")
    r_pdf, f_pdf = _reply("demo4-stranger-full-advance", "L10")
    # what is written on the slip, from the scenario's labels (the generator's own record of the photo)
    slip = next(x for x in json.loads((f_photo.parents[1] / "labels.json").read_text()) if x["msg_id"] == r_photo["msg_id"])
    alt = "photo of a handwritten rate slip: " + " | ".join(slip["slip_text"])
    pk, dur = peaks(f_voice)
    info, lines = pdf_info(f_pdf), pdf_text(f_pdf)
    terms = lines[next(i for i, ln in enumerate(lines) if ln.startswith("Terms")):]
    terms = terms[:next((i for i, ln in enumerate(terms) if ln.startswith("For ")), len(terms))]
    secs = round(dur)

    def msg(mid: str, who: str, body: str, at: str, cls: str = "") -> str:
        return (f'<div class="m {cls}" id="m-{mid}" data-anim="in:{mid}" data-flow data-rise="22">'
                f'<div class="who">{e(who)}</div>{body}<div class="at">{e(at)}</div></div>')

    thread = "".join([
        msg("owner", "Owner", f'<div class="txt">{e(need)}</div>', "09:40", "out"),
        msg("text", sup[r_text["supplier_id"]], f'<div class="txt">{e(f_text.read_text().strip())}</div>',
            _clock(r_text["ts"])),
        msg("voice", sup[r_voice["supplier_id"]],
            f'<div class="vn"><i></i>{wave_svg(pk)}<span>{secs // 60}:{secs % 60:02d}</span></div>',
            _clock(r_voice["ts"])),
        msg("photo", sup[r_photo["supplier_id"]], f'<div class="ph"><img alt="{e(alt)}" src="{f_photo.as_uri()}"></div>',
            _clock(r_photo["ts"])),
        msg("pdf", sup[r_pdf["supplier_id"]],
            f'<div class="file"><div class="ic">PDF</div><div><b>{e(info.get("Title", f_pdf.name))}</b>'
            f'<span>{e(info.get("Pages", "1"))} page · PDF · {f_pdf.stat().st_size / 1024:.1f} KB</span></div></div>'
            f'<div class="doc">{e(chr(10).join(terms))}</div>', _clock(r_pdf["ts"])),
    ])
    name = buyer["name"].split(" (")[0]
    promise = (
        '<div id="promise" data-anim="promise"><h1 data-anim="name">Molbhav</h1>'
        '<div class="gl" data-anim="name">मोल-भाव · <b>“haggling”</b></div><ul>'
        '<li data-anim="p1">Reads every reply</li>'
        '<li data-anim="p2">Works out the true landed cost</li>'
        '<li data-anim="p3">Bargains in the supplier’s own language, inside the owner’s limits</li>'
        '<li data-anim="p4" class="key">Never commits money without the owner’s yes</li></ul></div>')
    body = (f'<div id="chat"><div id="chead"><div class="av">{e(name[0])}</div><div><b>{e(name)}, {e(buyer["city"])}</b> '
            f'<span>· supplier chats on WhatsApp</span></div></div><div id="thread">{thread}</div></div>{promise}')
    # `shift` slides the chat to the left to make room for the promise
    js = ("window.__page={anim(n,p){if(n==='shift'){document.getElementById('chat').style.transform="
          "`translateX(${-252*p}px)`;return true}}};")
    return _doc(INTRO_CSS, body, js)


INTRO_ANIMS = ["in:owner", "in:text", "in:voice", "in:photo", "in:pdf", "shift", "promise", "name", "p1", "p2", "p3", "p4"]


# ---------------------------------------------------------------- measured

MEASURED_CSS = """
.wrap{position:absolute;left:96px;right:96px;top:26px;bottom:18px;display:flex;flex-direction:column}
h1{margin:0 0 4px;font-size:34px;line-height:1.2;font-weight:700}
.sub{font-size:19px;color:var(--mut);margin-bottom:22px}
.row{display:grid;grid-template-columns:300px 1fr 170px;align-items:center;gap:22px;margin-bottom:16px}
.row .who{font-size:23px;font-weight:600;line-height:1.2}.row .who span{display:block;font-size:16px;font-weight:400;color:var(--mut)}
.track{height:46px;border-radius:8px;background:#16222a;overflow:hidden}
.fill{height:100%;width:0;border-radius:8px;background:#5b6b75}.row.me .fill{background:var(--ok)}
.num{font-size:50px;font-weight:700;line-height:1;white-space:nowrap}.num span{font-size:21px;font-weight:500;color:var(--mut)}
.cavs{display:grid;grid-template-columns:1fr 1fr;gap:22px;margin-top:10px}
.cav{border-left:4px solid var(--warn);padding:6px 0 6px 18px}
.cav b{display:block;font-size:25px;line-height:1.25;font-weight:600}.cav span{display:block;font-size:17px;color:var(--mut);margin-top:6px}
.src{margin-top:auto;font-size:16px;color:var(--mut)}.src code{font:16px "Noto Sans Mono",monospace;color:#c6d0d6}
"""
CONFIGS = [("full", "Molbhav", "SIE reading, rules and ledger in code", "me"),
           ("baseline", "Plain frontier model", "given the same inputs", ""),
           ("no_sie", "Molbhav without SIE", "the frontier model does the reading", "")]


def measured_page(summaries: list[str]) -> str:
    by: dict = {}
    for p in summaries:
        by |= json.loads((ROOT / p).read_text())["by_config"]
    n = max(a["n"] for a in by.values())
    rows = "".join(
        f'<div class="row {cls}" id="row-{cfg}" data-anim="row:{cfg}"><div class="who">{e(name)}<span>{e(note)}</span></div>'
        f'<div class="track"><div class="fill" id="fill-{cfg}" data-to="{by[cfg]["deals"] / n:.6f}"></div></div>'
        f'<div class="num"><b id="num-{cfg}" data-to="{by[cfg]["deals"]}">0</b> <span>of {n} deals</span></div></div>'
        for cfg, name, note, cls in CONFIGS if cfg in by)
    f, b = by["full"], by["baseline"]
    pct = lambda a: f"{100 * a['mean_savings_vs_best_first_quote']:.1f}%"
    cav = (f'<div class="cavs"><div class="cav" id="cav1" data-anim="cav1"><b>Prices came out about the same</b>'
           f'<span>Mean saving against the best first quote: Molbhav {pct(f)}, plain model {pct(b)}</span></div>'
           f'<div class="cav" id="cav2" data-anim="cav2"><b>The judge caught {f["unsupported_claims"]} statements '
           f'that misquoted a competitor’s price</b><span>All from one cause: a loading charge in a footnote that '
           f'the reader missed (README, hold-out section)</span></div></div>')
    src = ('<div class="src" id="src" data-anim="src">Every number here is read from '
           + ", ".join(f"<code>{e(p)}</code>" for p in summaries)
           + f". n = {n}, one run each, simulated suppliers, amended judge, no significance test; limit breaches: "
           + ", ".join(str(by[c]["limit_breaches"]) for c, *_ in CONFIGS if c in by) + ".</div>")
    body = (f'<div class="wrap"><h1 id="mh" data-anim="head">{n} held-out negotiations the builders never saw</h1>'
            f'<div class="sub" data-anim="head">Simulated suppliers · code frozen before the run · deals reached</div>'
            f'{rows}{cav}{src}</div>')
    js = ("window.__page={anim(n,p){const m=/^bar:(.+)$/.exec(n);if(!m)return false;const f=document.getElementById('fill-'+m[1]),"
          "x=document.getElementById('num-'+m[1]);f.style.width=(100*p*f.dataset.to)+'%';"
          "x.textContent=Math.round(p*x.dataset.to);x.parentElement.style.opacity=Math.min(1,5*p);return true}};")
    return _doc(MEASURED_CSS, body, js)


MEASURED_ANIMS = ["head", "row:full", "bar:full", "row:baseline", "bar:baseline", "row:no_sie", "bar:no_sie", "cav1", "cav2", "src"]


# ---------------------------------------------------------------- closing card

OUTRO_CSS = """
.wrap{position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center}
h1{margin:0;font-size:92px;line-height:1;font-weight:700;letter-spacing:-.01em}
.gl{font-size:34px;color:var(--mut);margin:14px 0 34px}.gl b{color:var(--tx);font-weight:500}
.links{display:grid;grid-template-columns:auto auto;gap:12px 26px;text-align:left;align-items:baseline}
.links span{font-size:22px;color:var(--mut);text-align:right}.links b{font:500 27px "Noto Sans Mono",monospace;color:var(--tx)}
.foot{margin-top:34px;font-size:19px;color:var(--mut)}
"""


def outro_page(links: list[tuple[str, str]]) -> str:
    rows = "".join(f"<span>{e(k)}</span><b>{e(u.removeprefix('https://'))}</b>" for k, u in links)
    body = ('<div class="wrap"><h1 id="name" data-anim="name">Molbhav</h1>'
            '<div class="gl" id="gloss" data-anim="gloss">मोल-भाव · it means <b>“haggling”</b></div>'
            f'<div class="links" id="links" data-anim="links">{rows}</div>'
            '<div class="foot" data-anim="links">Every supplier in this video is simulated. Every number comes from '
            'a file in the repo.</div></div>')
    return _doc(OUTRO_CSS, body)


OUTRO_ANIMS = ["name", "gloss", "links"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("page", choices=["intro", "measured", "outro"])
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    sb = json.loads((ROOT / "demo" / "storyboard.json").read_text())
    if a.page == "intro":
        doc = intro_page()
    elif a.page == "measured":
        doc = measured_page(sb["summary"])
    else:
        from molbhav.ui import deck

        doc = outro_page([x for x in deck.LINKS if x[0] != "Video"])
    Path(a.out).write_text(doc)
    print(a.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
