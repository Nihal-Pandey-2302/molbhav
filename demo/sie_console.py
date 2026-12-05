#!/usr/bin/env python3
"""The video's "SIE at work" scene: a recorded live SIE session (console.txt) shown as a terminal, revealed
call by call, with a side list of the steps and their real latencies.

The text is the console output as written by `molbhav.sie.live_demo`; nothing is reworded. Two things are added
around it: redaction (a supplier GSTIN and phone number in the PDF's first lines are covered by a box, as in the
rest of the video), and, beside the step that reads the slip photo, the photo itself. The reveal is faster than
the session ran (model loads took minutes); the latencies shown are the real ones.

Usage (writes the page; blocks stay hidden until the recorder reveals them): uv run python demo/sie_console.py
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
CONSOLE = ROOT / "bench" / "results" / "sie-live-2026-12-05" / "console.txt"
GSTIN = re.compile(r"\b\d{2}[A-Z]{5}\d{4}[A-Z][A-Z\d]Z[A-Z\d]\b")
PHONE = re.compile(r"\+91[ \d]*\d…?")
BOX = '<span class="red" title="hidden">hidden</span>'


def blocks(text: str) -> list[list[str]]:
    """Header, one block per `$ ...` step, and the closing summary, split on blank lines."""
    out: list[list[str]] = []
    cur: list[str] = []
    for line in text.splitlines():
        if not line.strip():
            if cur:
                out.append(cur)
                cur = []
            continue
        cur.append(line)
    if cur:
        out.append(cur)
    return out


def redact(line: str) -> tuple[str, bool]:
    """HTML for one console line, with GSTIN and phone shapes boxed. Returns (html, redacted?)."""
    esc = html.escape(line)
    new = PHONE.sub(BOX, GSTIN.sub(BOX, esc))
    return new, new != esc


def _line_html(line: str) -> str:
    h, _ = redact(line)
    cls = "cmd" if line.startswith("$ ") else "time" if line.lstrip().startswith("⏱") else (
        "verdict" if re.search(r"→ (PASS|BLOCK|ASK|quote|counter|refuse|TMT-)", line) else "")
    return f'<div class="l {cls}">{h or "&nbsp;"}</div>'


def _breakable(model: str) -> str:
    """A model id that may wrap after a slash, a colon or an arrow, never inside a word."""
    return re.sub(r"(/|:|→ )", r"\1<wbr>", html.escape(model))


def step_title(block: list[str]) -> tuple[str, str]:
    """('SIE extract · whisper…', '46.7 s') from a step block."""
    head = block[0].removeprefix("$ ")
    t = next((x.strip() for x in block if x.lstrip().startswith("⏱")), "")
    m = re.match(r"⏱ ([\d.]+ \w+)", t)
    return head, (m.group(1) if m else "")


def page(text: str) -> tuple[str, list[int]]:
    """The HTML page and, per block, how many lines it has. Block i is `#b{i}` (hidden until the recorder reveals
    it through `__stage.anim('b{i}', p)`), its lines are `#b{i}l{j}`, and its entry in the side list is `#s{i}`."""
    from pages import BASE_CSS  # the look shared by every page of the video

    bl = blocks(text)
    body = []
    side = []
    for i, b in enumerate(bl):
        lines = "".join(_line_html(x).replace('<div class="l', f'<div id="b{i}l{j}" class="l', 1)
                        for j, x in enumerate(b))
        # the input itself beside the step that reads a photo, so the reading can be compared with the slip
        img = next((ROOT / m.group(1) for x in b if (m := re.match(r"\s*input: (\S+\.jpe?g)$", x))
                    and (ROOT / m.group(1)).is_file()), None)
        pic = f'<div class="inp"><img alt="the photo this step reads" src="{img.as_uri()}"></div>' if img else ""
        body.append(f'<div class="blk" id="b{i}" data-anim="b{i}" data-flow>{pic}{lines}</div>')
        if b[0].startswith("$ "):
            head, lat = step_title(b)
            parts = [p.strip() for p in head.split(" · ")]
            call = parts[0].removeprefix("SIE ")
            model = parts[1] if len(parts) > 1 and parts[1] != "-" else "list the models served"
            what = parts[2] if len(parts) > 2 else ""
            side.append(f'<li id="s{i}"><span class="n">{html.escape(what)}</span>'
                        f'<span class="m">{html.escape(call)} · {_breakable(model)}</span>'
                        f'<span class="t">{html.escape(lat)}</span></li>')
    css = BASE_CSS + """
#content{display:grid;grid-template-columns:1fr 316px}
#term{overflow:hidden;min-height:0;padding:16px 26px 520px;font:15px/1.5 "Noto Sans Mono","Noto Sans Devanagari",monospace}
.blk{margin-bottom:20px;position:relative}
.l{white-space:pre;width:fit-content}.cmd{color:#53bdeb;font-weight:700}.time{color:var(--warn)}.verdict{color:var(--ok)}
.red{background:#000;color:#555;border:1px solid #333;padding:0 .6em;font-size:15px}
.inp{position:absolute;right:0;top:52px;width:380px;height:170px;overflow:hidden;border-radius:6px;border:1px solid var(--line)}
.inp img{display:block;width:495px;margin:-74px 0 0 -52px}
aside{min-height:0;background:var(--panel);border-left:1px solid var(--line);padding:14px 16px;overflow:hidden}
aside h3{margin:2px 0 10px;font-size:15px;font-weight:600;color:var(--mut);text-transform:uppercase;letter-spacing:.05em}
aside ol{margin:0;padding-left:24px;font-size:15px}aside li{margin-bottom:7px;color:#56656f;line-height:1.3}
aside li.on{color:var(--tx)}aside li.on::marker{color:var(--ok)}aside .n{display:block;font-weight:600;font-size:16px}
aside .m{display:block;font-size:15px;overflow-wrap:anywhere}aside .t{display:block;color:var(--warn);font-size:15px}
aside li:not(.on) .t{visibility:hidden}
"""
    js = ("window.__page={anim(n,p){const m=/^b(\\d+)$/.exec(n);if(m){const s=document.getElementById('s'+m[1]);"
          "if(s)s.classList.toggle('on',p>0)}return false}};")
    doc = (f"<!doctype html><html lang=en><head><meta charset=utf-8><style>{css}</style></head><body><div id=content>"
           f"<section id=term>{''.join(body)}</section>"
           f"<aside><h3>Calls in this session, with real SIE latency</h3><ol>{''.join(side)}</ol></aside>"
           f"</div><script>{js}</script></body></html>")
    return doc, [len(b) for b in bl]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "demo" / "out" / "sie-console.html"))
    a = ap.parse_args()
    doc, sizes = page(CONSOLE.read_text())
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(doc)
    print(json.dumps({"out": a.out, "blocks": sizes}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
