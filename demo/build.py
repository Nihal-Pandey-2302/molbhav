#!/usr/bin/env python3
"""The one command that rebuilds the demo video from demo/storyboard.json.

  nice -n 10 uv run python demo/build.py                      # the voice named in the storyboard
  nice -n 10 uv run python demo/build.py --engine recording   # around a person's reading in demo/out/voice/

Steps, each a script that can also be run on its own:

  0. lint      molbhav ui demo      the storyboard against the run folders, the SIE session and eval's summaries
  1. voice     demo/narrate.py      one clip per sentence, measured; the timeline, the captions and the mixed track
  2. picture   demo/record_all.py   every frame from the timeline by frame index, checked while recording; the encode
  3. checks    demo/verify.py       the encoded file: container, sharpness, voice against captions, picture against voice

If every check passes, the results are copied to where they are committed: demo/demo-final.mp4,
demo/demo-final.redactions.txt, demo/captions.srt, demo/narration.md, demo/checks.md (written by verify.py),
demo/deck-still.png (the frame the pitch deck shows) and docs/YOUTUBE.md. If a check fails nothing is copied
and everything stays in demo/out/ for a look; `--deliver` then copies that build out anyway, and demo/checks.md
keeps saying what failed.

Afterwards the intermediate files are deleted (frames, clips, the mixed track, and the speech recogniser's
model in ~/.cache/molbhav/asr/) unless --keep is given. demo/out/voice/ (a person's recordings) and
demo/out/voice-audition/ are never touched.

The video may be at most 300 s (the brief's limit is five minutes); outside the storyboard's `target_s` is a warning.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "demo"))
OUT = ROOT / "demo" / "out"
MAX_S = 300


def step(name: str, cmd: list[str]) -> None:
    print(f"\n== {name}: {' '.join(cmd[1:])}", flush=True)
    t0 = time.time()
    rc = subprocess.run(cmd, cwd=ROOT, check=False).returncode
    print(f"== {name}: exit {rc} after {time.time() - t0:.0f} s", flush=True)
    if rc:
        raise SystemExit(f"{name} failed; nothing was copied out of demo/out/")


def deliver(sb: dict) -> list[Path]:
    from molbhav.ui import deck
    from molbhav.ui import timeline as T

    tl = json.loads((OUT / "timeline.json").read_text())
    demo = ROOT / "demo"
    made = []
    for src, dst in ((OUT / "demo-final.mp4", demo / "demo-final.mp4"),
                     (OUT / "demo-final.redactions.txt", demo / "demo-final.redactions.txt"),
                     (OUT / "captions.srt", demo / "captions.srt"),
                     (OUT / "stills" / f"{sb['deck_still']}.png", demo / "deck-still.png")):
        shutil.copyfile(src, dst)
        made.append(dst)
    (demo / "narration.md").write_text(T.narration_md(tl))
    # the description on YouTube links the file in the repo, not the page it is on
    links = [(k, deck.VIDEO_FILE if k == "Video" else u) for k, u in deck.LINKS]
    (ROOT / "docs" / "YOUTUBE.md").write_text(T.youtube_md(tl, sb["youtube"], links))
    return [*made, demo / "narration.md", demo / "checks.md", ROOT / "docs" / "YOUTUBE.md"]


def cleanup() -> None:
    import asr

    for p in (OUT / "frames", OUT / "clips", asr.CACHE / "models"):
        shutil.rmtree(p, ignore_errors=True)
    for p in (OUT / "narration.wav", OUT / "frames.json"):
        p.unlink(missing_ok=True)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--engine", help="voice engine instead of the storyboard's (kokoro, piper, command, recording)")
    ap.add_argument("--keep", action="store_true", help="keep frames, clips and the recogniser's model after the build")
    ap.add_argument("--deliver", action="store_true",
                    help="build nothing: copy out the last build in demo/out/ although a check failed (demo/checks.md says which)")
    a = ap.parse_args()
    from molbhav.ui import demo as lint
    from molbhav.ui import timeline as T

    sb_path = ROOT / "demo" / "storyboard.json"
    sb = json.loads(sb_path.read_text())
    if a.deliver:
        res = json.loads((OUT / "checks.json").read_text())
        if (OUT / "demo-final.mp4").stat().st_mtime > (OUT / "checks.json").stat().st_mtime:
            raise SystemExit("demo/out/demo-final.mp4 is newer than its checks; run demo/verify.py first")
        made = deliver(sb)
        print(f"checks {'pass' if res['ok'] else 'FAILED (see demo/checks.md)'}; copied or written:\n  "
              + "\n  ".join(str(p.relative_to(ROOT)) for p in made))
        return 0
    t0 = time.time()
    print("== lint", flush=True)
    if lint.build(sb_path, OUT, strict=True):
        raise SystemExit("the storyboard has problems (demo/out/problems.txt); nothing was built")
    py = [sys.executable]
    step("voice", [*py, "demo/narrate.py", *(["--engine", a.engine] if a.engine else [])])
    tl = json.loads((OUT / "timeline.json").read_text())
    if tl["total_s"] > MAX_S:
        raise SystemExit(f"the video would be {T.clock(tl['total_s'])}; the limit is {T.clock(MAX_S)}. Shorten the narration.")
    if not tl["in_target"]:
        print(f"warning: {T.clock(tl['total_s'])} is outside the target of {T.clock(tl['target_s'][0])} to {T.clock(tl['target_s'][1])}", flush=True)
    step("picture", [*py, "demo/record_all.py"])
    step("checks", [*py, "demo/verify.py"])
    made = deliver(sb)
    print("\ncopied or written:\n  " + "\n  ".join(str(p.relative_to(ROOT)) for p in made))
    if not a.keep:
        cleanup()
        print("intermediate files deleted (frames, clips, mixed track, recogniser model)")
    print(f"done in {time.time() - t0:.0f} s. Next: uv run molbhav ui deck (the deck shows demo/deck-still.png) and commit.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
