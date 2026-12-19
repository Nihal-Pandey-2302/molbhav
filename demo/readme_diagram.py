"""The README's "What runs where" diagram, drawn as an SVG in the console's design tokens (molbhav.css).

    uv run python demo/readme_diagram.py            # writes docs/img/readme/architecture.svg

The same content as the mermaid chart in docs/ARCHITECTURE.md, laid out to be read at GitHub's 838 px column: three
bands top to bottom (SIE reads, plain Python does the money, SIE guards), every label 14 px or larger, on its own
solid card so it reads in GitHub's light and dark themes. The console's font (Anek Latin, OFL) is embedded so the
text measures the same wherever the image is shown.
"""

from __future__ import annotations

import base64
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "img" / "readme" / "architecture.svg"
FONT = ROOT / "src" / "molbhav" / "ui" / "static" / "fonts" / "AnekLatin-latin.woff2"

# molbhav.css tokens
PAPER, SURFACE, INK, INK2, INK3, LINE = "#F8F1E4", "#FFFDF8", "#2B2118", "#5C4C3C", "#6E5D4B", "#E3D6BE"
BRAND, BRAND_SOFT, BRAND_LINE = "#233A68", "#E4E9F4", "#C4CEE6"
GREEN_INK, GREEN_BG, GREEN_LINE = "#14482E", "#DDF0E3", "#B7DCC3"
SAFFRON, SAFFRON_BG, SAFFRON_LINE = "#7F5200", "#FFF0C9", "#EBD08A"

W = 838
X0, X1 = 32, W - 32  # inner edges of a band
BOX_H = 84


def esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def box(x: float, y: float, w: float, title: str, sub: list[str], *, h: float = BOX_H, edge: str = LINE,
        fill: str = SURFACE, ink: str = INK, dash: str = "") -> str:
    d = f' stroke-dasharray="{dash}"' if dash else ""
    out = [f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="10" fill="{fill}" stroke="{edge}" stroke-width="1.5"{d}/>']
    ty = y + 28 if sub else y + h / 2 + 6
    out.append(f'<text x="{x + 14}" y="{ty}" class="t" fill="{ink}">{esc(title)}</text>')
    for i, line in enumerate(sub):
        out.append(f'<text x="{x + 14}" y="{ty + 23 + 20 * i}" class="s">{esc(line)}</text>')
    return "\n".join(out)


def band(y: float, h: float, label: str, fill: str, edge: str, ink: str, x: float = 16, w: float = W - 32) -> str:
    return (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="14" fill="{fill}" stroke="{edge}" stroke-width="1.5"/>\n'
            f'<text x="{x + w - 16}" y="{y + 26}" class="h" fill="{ink}" text-anchor="end">{esc(label)}</text>')


def arrow(points: list[tuple[float, float]], *, dotted: bool = False, label: str = "", at: tuple[float, float] = (0, 0)) -> str:
    p = " ".join(f"{x},{y}" for x, y in points)
    d = ' stroke-dasharray="2 5" stroke-linecap="round"' if dotted else ""
    out = f'<polyline points="{p}" fill="none" stroke="{INK2}" stroke-width="1.75"{d} marker-end="url(#a)"/>'
    if label:
        out += f'\n<text x="{at[0]}" y="{at[1]}" class="l">{esc(label)}</text>'
    return out


def row(n: int, gap: float) -> tuple[float, list[float]]:
    w = (X1 - X0 - gap * (n - 1)) / n
    return w, [X0 + i * (w + gap) for i in range(n)]


def svg() -> str:
    font = base64.b64encode(FONT.read_bytes()).decode()
    parts: list[str] = []

    # the input
    parts.append(box(X0, 20, 300, "Supplier reply", ["text · voice note · photo · PDF"], h=64))
    # band 1: SIE reads
    y1 = 112
    parts.append(band(y1, 140, "Superlinked SIE: reading", BRAND_SOFT, BRAND_LINE, BRAND))
    w, xs = row(3, 44)
    by = y1 + 42
    reads = [("Read", ["Whisper · docling · OCR"]), ("Fields and intent", ["Gemma-4-31B · GLiNER2"]),
             ("Item match", ["bge-m3 + reranker"])]
    for x, (t, s) in zip(xs, reads):
        parts.append(box(x, by, w, t, s, h=74, edge=BRAND_LINE))
    parts.append(arrow([(X0 + 60, 84), (X0 + 60, by)]))
    for i in range(2):
        parts.append(arrow([(xs[i] + w, by + 37), (xs[i + 1] - 2, by + 37)]))
    match_mid = xs[2] + w / 2

    # band 2: plain Python, all the money
    y2 = y1 + 140 + 36
    parts.append(band(y2, 160, "Plain Python: all the money", GREEN_BG, GREEN_LINE, GREEN_INK))
    w2, xs2 = row(4, 28)
    by2 = y2 + 42
    money = [("Landed cost", ["per unit, with", "a formula trail"]), ("Owner's limits", ["and rules"]),
             ("Draft", ["templates fill", "every figure"]), ("Claim check", ["every figure", "on record"])]
    for x, (t, s) in zip(xs2, money):
        parts.append(box(x, by2, w2, t, s, h=98, edge=GREEN_LINE))
    mid = y1 + 140 + 18
    parts.append(arrow([(match_mid, by + 74), (match_mid, mid), (xs2[0] + 40, mid), (xs2[0] + 40, by2)]))
    for i in range(3):
        parts.append(arrow([(xs2[i] + w2, by2 + 49), (xs2[i + 1] - 2, by2 + 49)]))
    draft_x = xs2[2]

    # row 3: the frontier model under the draft (dotted: it only feeds the draft), the SIE guard under the claim check
    y3 = y2 + 160 + 36
    fw = xs2[3] - 28 - X0
    parts.append(box(X0, y3 + 14, fw, "Frontier model", ["greeting and closing; reads a quote only if SIE's reading fails a check"],
                     h=74, edge=INK3, dash="6 5"))
    fa = draft_x + w2 / 2
    parts.append(arrow([(fa, y3 + 14), (fa, by2 + 98 + 2)], dotted=True))
    gx, gw = xs2[3], w2
    parts.append(band(y3, 152, "Superlinked SIE", BRAND_SOFT, BRAND_LINE, BRAND, x=gx - 16, w=gw + 32))
    gy = y3 + 42
    parts.append(box(gx, gy, gw, "Guard", ["rules, then", "Gemma-4-31B"], h=94, edge=BRAND_LINE))
    ga = gx + 24
    parts.append(arrow([(ga, by2 + 98), (ga, gy - 2)]))

    # row 4: who acts on a message that passed
    y4 = y3 + 152 + 40
    oh = 56
    sent_x, own_w = gx - 16, 210
    own_x = sent_x - 40 - own_w
    parts.append(box(own_x, y4, own_w, "Owner approves", [], h=oh, edge=SAFFRON_LINE, fill=SAFFRON_BG, ink=SAFFRON))
    parts.append(box(sent_x, y4, W - 16 - sent_x, "Sent to the supplier", [], h=oh))
    parts.append(arrow([(ga, gy + 94), (ga, y4 - 2)], label="otherwise", at=(ga + 10, y4 - 14)))
    ya = gy + 72
    parts.append(arrow([(gx, ya), (own_x + own_w / 2, ya), (own_x + own_w / 2, y4 - 2)],
                       label="commits money", at=(own_x + own_w / 2 + 10, y4 - 14)))

    h = y4 + oh + 20
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{h}" viewBox="0 0 {W} {h}" role="img" font-family="'Anek Latin','Noto Sans',system-ui,sans-serif">
<title>What runs where: SIE reads each reply and guards each message; plain Python does all the money; a frontier model only drafts the greeting and closing, or reads a quote if SIE's reading fails a check</title>
<style>
@font-face{{font-family:'Anek Latin';font-weight:400 800;src:url(data:font/woff2;base64,{font}) format('woff2')}}
.t{{font-size:18px;font-weight:650}} .s{{font-size:15px;fill:{INK2}}} .h{{font-size:15px;font-weight:700;letter-spacing:.02em}}
.l{{font-size:14px;fill:{INK3};font-weight:600}}
</style>
<defs><marker id="a" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{INK2}"/></marker></defs>
<rect x="0.75" y="0.75" width="{W - 1.5}" height="{h - 1.5}" rx="20" fill="{PAPER}" stroke="{LINE}" stroke-width="1.5"/>
{chr(10).join(parts)}
</svg>
"""


def main() -> int:
    OUT.write_text(svg())
    print(f"{OUT.relative_to(ROOT)}  {OUT.stat().st_size // 1024} KB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
