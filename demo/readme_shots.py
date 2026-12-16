"""The README's pictures, made the same way every time: staged console and phone states from demo/review_states.py
(recorded sessions, no SIE or model call), cut to the first screen and saved small into docs/img/readme/.

    uv run python demo/readme_shots.py                       # shoot the states, then cut and save
    uv run python demo/readme_shots.py --from <review dir>   # cut and save shots review_states already made

The hero is the console at 1440x900; the walk is phone-width (390), the console's own phone layout beside the
supplier's phone page. Each is reduced to a 256-colour palette so it stays under LIMIT bytes.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "img" / "readme"
LIMIT = 300 * 1024
# README name -> (review_states state, viewport, crop boxes in that viewport's full-page shot). Each box ends on a
# clean boundary (between cards, never through a line), and the two shots of a step come out about the same height.
# Several boxes are stacked into one picture: only for the judge page, whose middle is empty paper.
SHOTS = {
    "hero": ("readme-flip", "1440x900", [(0, 0, 1440, 900)]),  # the order to approve and the ranking, lowest quote flagged
    "1-request": ("request-parsed", "390x844", [(0, 0, 390, 537)]),  # the request in four languages
    "1-phone-pick": ("judge-pick", "390x844", [(0, 0, 390, 335), (0, 762, 390, 844)]),  # the card, then the bottom button
    "2-phone-reply": ("readme-phone-reply", "390x844", [(0, 0, 390, 652)]),  # the photo quote whole, under the header
    "2-voice-read": ("drawer-inspect-media", "390x844", [(0, 0, 390, 640)]),  # read and intent; the fields are step 3
    "3-photo-evidence": ("drawer-evidence-photo", "390x844", [(0, 0, 390, 672)]),
    "3-voice-evidence": ("drawer-evidence-voice", "390x844", [(0, 20, 390, 585)]),  # item match to the word times
    "4-ranked": ("readme-flip", "390x844", [(0, 748, 390, 1390)]),  # the ranking chart alone
    "4-formula": ("readme-flip-formula", "390x844", [(0, 0, 390, 730)]),  # the formula of the offer that flipped
    "5-why": ("drawer-why", "390x844", [(0, 0, 390, 765)]),
    "5-phone-tricks": ("supplier-breakit", "390x844", [(0, 0, 390, 625)]),  # header to the third question
    "6-approve": ("readme-approve", "390x844", [(0, 130, 390, 846)]),  # the approval card; same session as 6-approved
    "6-approved": ("neg-approved", "390x844", [(0, 130, 390, 790)]),  # the title, approved, what happened
}


def cut(src: Path, dst: Path, boxes: list[tuple[int, int, int, int]]) -> int:
    full = Image.open(src).convert("RGB")
    parts = [full.crop((x0, y0, min(x1, full.width), min(y1, full.height))) for x0, y0, x1, y1 in boxes]
    im = Image.new("RGB", (max(p.width for p in parts), sum(p.height for p in parts)), "white")
    y = 0
    for part in parts:
        im.paste(part, (0, y))
        y += part.height
    im.quantize(colors=256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE).save(dst, optimize=True)
    return dst.stat().st_size


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--from", dest="src", type=Path, help="a review_states output folder to cut from")
    a = ap.parse_args()
    src = a.src
    if src is None:
        src = Path(tempfile.mkdtemp(prefix="readme-shots-"))
        states = ",".join(sorted({st for st, _, _ in SHOTS.values()}))
        r = subprocess.run([sys.executable, "demo/review_states.py", "--out", str(src), "--sizes", "1440x900,390x844",
                            "--only", states], cwd=ROOT, check=False)
        if r.returncode:
            return r.returncode
    OUT.mkdir(parents=True, exist_ok=True)
    bad = 0
    for name, (state, size, boxes) in SHOTS.items():
        f = src / f"{state}-{size}.png"
        if not f.exists():
            print(f"missing {f}")
            bad += 1
            continue
        n = cut(f, OUT / f"{name}.png", boxes)
        flag = "" if n <= LIMIT else "  OVER LIMIT"
        bad += n > LIMIT
        print(f"{name}.png  {n // 1024} KB  {Image.open(OUT / f'{name}.png').size}  from {state}{flag}")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
