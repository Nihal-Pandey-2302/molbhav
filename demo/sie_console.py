#!/usr/bin/env python3
"""The video's "SIE at work" segment: a recorded live SIE session (console.txt) shown as a terminal, revealed
call by call, with a side list of the steps and their real latencies.

The text is the console output as written by `molbhav.sie.live_demo`; nothing is reworded. The only change is
redaction: a supplier GSTIN and phone number in the PDF's first lines are covered by a box, as in the rest of
the video. The reveal is faster than the session ran (model loads took minutes); the latencies shown are the
real ones.

Usage (preview, writes an HTML file): uv run python demo/sie_console.py [--out /tmp/sie.html]
"""

from __future__ import annotations

import argparse
import html
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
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


def step_title(block: list[str]) -> tuple[str, str]:
    """('SIE extract · whisper…', '46.7 s') from a step block."""
    head = block[0].removeprefix("$ ")
    t = next((x.strip() for x in block if x.lstrip().startswith("⏱")), "")
    m = re.match(r"⏱ ([\d.]+ \w+)", t)
    return head, (m.group(1) if m else "")


def page(text: str) -> tuple[str, list[int]]:
    """The HTML page and, per block, how many lines it has (for timing)."""
    bl = blocks(text)
    body = []
    side = []
    for i, b in enumerate(bl):
        first = "".join(_line_html(x) for x in b[:2]) if b[0].startswith("$ ") else ""
        rest = "".join(_line_html(x) for x in (b[2:] if first else b))
        body.append(f'<div class="blk" id="b{i}"><div class="p0">{first}</div><div class="p1">{rest}</div></div>')
        if b[0].startswith("$ "):
            head, lat = step_title(b)
            parts = [p.strip() for p in head.split(" · ")]
            call = parts[0].removeprefix("SIE ")
            model = parts[1] if len(parts) > 1 and parts[1] != "-" else "list the models served"
            what = parts[2] if len(parts) > 2 else ""
            side.append(f'<li id="s{i}"><span class="n">{html.escape(what)}</span>'
                        f'<span class="m">{html.escape(call)} · {html.escape(model)}</span>'
                        f'<span class="t">{html.escape(lat)}</span></li>')
    css = """
body{margin:0;background:#0b141a;color:#e9edef;font:20px/1.32 'DejaVu Sans Mono','Noto Sans Mono','Noto Sans Devanagari',monospace;
 height:100vh;display:grid;grid-template-columns:1fr 390px;grid-template-rows:auto 1fr;overflow:hidden}
header{grid-column:1/3;background:#111b21;padding:10px 18px;font:600 20px system-ui,sans-serif;display:flex;gap:18px;align-items:center}
header .tag{background:#25d366;color:#000;border-radius:6px;padding:2px 10px;font-size:17px}
header .meta{color:#8696a0;font-weight:400;font-size:16px}
#term{overflow:hidden;min-height:0;padding:10px 18px 30px;scroll-behavior:auto}
.blk{display:none;margin-bottom:14px}.blk.on{display:block}.p1{display:none}.blk.full .p1{display:block}
.l{white-space:pre}.cmd{color:#53bdeb;font-weight:700}.time{color:#e9b44c}.verdict{color:#25d366}
.red{background:#000;color:#555;border:1px solid #333;padding:0 .6em;font-size:14px;vertical-align:middle}
aside{min-height:0;background:#111b21;border-left:1px solid #222d34;padding:12px 14px;font:15px/1.35 system-ui,sans-serif;overflow:hidden}
aside h3{margin:2px 0 10px;font-size:14px;color:#8696a0;text-transform:uppercase;letter-spacing:.05em}
aside ol{margin:0;padding-left:22px}aside li{margin-bottom:9px;color:#5b6b75}aside li.on{color:#e9edef}
aside li.done::marker{color:#25d366}aside .n{display:block;font-weight:600}aside .m{display:block;font-size:13px;word-break:break-all}
aside .t{display:block;color:#e9b44c;font-size:13px}aside li:not(.done) .t{visibility:hidden}
"""
    js = """
function show(i){const b=document.getElementById('b'+i);if(!b)return;b.classList.add('on');
 const s=document.getElementById('s'+i);if(s)s.classList.add('on');scrollEnd()}
function full(i){const b=document.getElementById('b'+i);if(!b)return;b.classList.add('on','full');
 const s=document.getElementById('s'+i);if(s)s.classList.add('on','done');scrollEnd()}
function scrollEnd(){const t=document.getElementById('term');t.scrollTop=t.scrollHeight}
"""
    doc = (f"<!doctype html><html><head><meta charset=utf-8><style>{css}</style></head><body>"
           f"<header><span class=tag>SIE at work</span><span>Real calls to a local Superlinked SIE container"
           f"</span><span class=meta>bench/results/sie-live-2026-12-05/console.txt · recorded 2026-12-05 · "
           f"model-load waits shortened</span></header>"
           f"<section id=term>{''.join(body)}</section>"
           f"<aside><h3>Calls, with real SIE latency</h3><ol>{''.join(side)}</ol></aside>"
           f"<script>{js}</script></body></html>")
    return doc, [len(b) for b in bl]


def events(sizes: list[int], seconds: float) -> list[tuple[float, str]]:
    """When to show each block: header at once; each step's command line first, its result 0.8 s later;
    time per block grows with its length; the closing lines stay up for the last 3 s."""
    weights = [1.5 + 0.12 * n for n in sizes[1:-1]]
    avail = seconds - 1.5 - 3.5
    scale = avail / sum(weights)
    ev: list[tuple[float, str]] = [(0.0, "full(0)")]
    t = 1.5
    for i, w in enumerate(weights, 1):
        ev.append((t, f"show({i})"))
        ev.append((t + 0.8, f"full({i})"))
        t += w * scale
    ev.append((seconds - 3.5, f"full({len(sizes) - 1})"))
    return ev


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "demo" / "out" / "sie-console.html"))
    ap.add_argument("--all", action="store_true", help="show every block (for a still preview)")
    a = ap.parse_args()
    doc, sizes = page(CONSOLE.read_text())
    if a.all:
        doc = doc.replace("</body>", "<script>" + ";".join(f"full({i})" for i in range(len(sizes)))
                          + "</script></body>")
    Path(a.out).write_text(doc)
    print(json.dumps({"out": a.out, "blocks": sizes, "events": events(sizes, 42)[:4]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
