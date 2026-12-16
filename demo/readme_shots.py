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
# README name -> (review_states state, viewport, crop box in that viewport's full-page shot). The walk is all phone-width
# (the console is responsive), so each row of the README table pairs two pictures of one width.
PHONE = (0, 0, 390, 844)
SHOTS = {
    "hero": ("readme-hero", "1440x900", (0, 0, 1440, 900)),
    "1-request": ("request-parsed", "390x844", PHONE),
    "1-phone-pick": ("judge-pick", "390x844", PHONE),
    "2-phone-reply": ("supplier-phone", "390x844", PHONE),
    "2-voice-read": ("drawer-inspect-media", "390x844", PHONE),
    "3-photo-evidence": ("drawer-evidence-photo", "390x844", PHONE),
    "3-voice-evidence": ("drawer-evidence-voice", "390x844", PHONE),
    "4-ranked": ("readme-hero", "390x844", (0, 820, 390, 1664)),
    "4-formula": ("drawer-formula", "390x844", PHONE),
    "5-why": ("drawer-why", "390x844", PHONE),
    "5-phone-tricks": ("supplier-breakit", "390x844", PHONE),
    "6-approve": ("neg-live-flagged", "390x844", PHONE),
    "6-approved": ("neg-approved", "390x844", PHONE),
}


def cut(src: Path, dst: Path, box: tuple[int, int, int, int]) -> int:
    im = Image.open(src).convert("RGB")
    x0, y0, x1, y1 = box
    im = im.crop((x0, y0, min(x1, im.width), min(y1, im.height)))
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
    for name, (state, size, box) in SHOTS.items():
        f = src / f"{state}-{size}.png"
        if not f.exists():
            print(f"missing {f}")
            bad += 1
            continue
        n = cut(f, OUT / f"{name}.png", box)
        flag = "" if n <= LIMIT else "  OVER LIMIT"
        bad += n > LIMIT
        print(f"{name}.png  {n // 1024} KB  from {state}{flag}")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
