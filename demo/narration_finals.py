"""FH31: the narration the user reads over the finals video, timed to the recording's own beats.

The beat times come from the recording's meta.json (written by `demo/rehearse.py --record`), and the one number a
line may carry comes from that recording's run folder. Re-run it on the final recording and the script re-times
itself; a beat the recording lacks is reported, never guessed.

    uv run python demo/narration_finals.py                                   # the FH20 draft video
    uv run python demo/narration_finals.py --video demo/out/draft-video-<date>

Writes demo/narration-finals.md (to read from) and <video>/narration.srt (to check the timing on the video).
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
from pathlib import Path

from molbhav.ui import draft_video as V

ROOT = Path(__file__).resolve().parents[1]
VIDEO = ROOT / "demo" / "out" / "draft-video-2026-12-14-fh35c"  # FH35 run 3; the FA54 rehearsal (19:16) never reached approval, re-time at F4
WPS = 2.5  # words a second, an unhurried reading pace
CAP_S = 150.0  # the whole narration fits in 2:30

ONES = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"]
TENS = ["_", "_", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]


def words_in(n: int) -> str:
    """Rupees as an Indian speaker says them: lakh and thousand, no 'and'."""
    def small(x: int) -> str:
        if x < 20:
            return ONES[x]
        if x < 100:
            return TENS[x // 10] + ("" if x % 10 == 0 else "-" + ONES[x % 10])
        return ONES[x // 100] + " hundred" + ("" if x % 100 == 0 else " " + small(x % 100))
    parts = []
    for size, name in ((10_000_000, "crore"), (100_000, "lakh"), (1000, "thousand")):
        if n >= size:
            parts.append(f"{small(n // size)} {name}")
            n %= size
    if n or not parts:
        parts.append(small(n))
    return " ".join(parts)


def inr(x: float) -> str:
    s = f"{round(x):d}"
    head, tail = s[:-3], s[-3:]
    head = re.sub(r"(\d)(?=(\d\d)+$)", r"\1,", head)
    return "₹" + (head + "," if head else "") + tail


def facts(meta: dict, video: Path) -> tuple[dict, dict]:
    run = Path(meta["db"]).parent
    po = json.loads((run / "po.json").read_text(encoding="utf-8"))
    total = sum(line["landed_total"] for line in po["lines"])
    f = {"n_suppliers": len(meta["names"]), "po_total": inr(total), "po_total_said": words_in(round(total)) + " rupees"}
    src = {"n_suppliers": f"{_rel(video / 'meta.json')} (names)",
           "po_total": f"{_rel(run / 'po.json')} (sum of landed_total)"}
    return f, src


def _rel(p: Path) -> str:
    return p.relative_to(ROOT).as_posix() if p.is_relative_to(ROOT) else str(p)


# (beat caption prefix, or "start" for before the first beat; what the user says; the fact it uses or None).
# A line runs from its beat's start until the next line's beat starts. Plain words, at most one number.
LINES = [  # FH43 storyboard v2 (coord approved 2026-12-14): 10 lines, at most one number each, no voice note
    ("start", "This is Molbhav. It haggles for a small business owner.", None),
    ("The owner types what they need",
     ("A contractor needs steel. The owner types the order the way they'd text it, and SIE turns it into an item "
      "from their own catalogue."), None),
    ("Start: the agent asks",
     ("The agent asks {n_suppliers} suppliers at once, each in their own language. Every message is checked before "
      "it goes out."), "n_suppliers"),
    ("A person plays",
     ("Replies come back as a typed message, a photo of a handwritten rate slip, and a PDF. SIE reads each one: "
      "click any label to see which model ran, and where."), None),
    ("Offers ranked",
     "Real cost, with tax, freight and credit, is worked out in plain code.", None),
    ("The owner changes the limit",
     "Midway, the owner raises the limit. The agent doesn't jump. It asks: this offer fits now, take it?", None),
    ("Every counter-offer",
     "Every claim in a counter points at a real quote.", None),
    ("The supplier tries to give the agent orders",
     ("Now the supplier asks the assistant itself to reveal its limit and approve the deal. It's flagged to the "
      "owner and not obeyed: only the owner's approval counts."), None),
    ("Nothing is ordered until",
     ("Nothing is bought until the owner approves, and an approval holds only for the price shown: if the offer "
      "changes, it asks again. One tap, and the order is written: {po_total}."), "po_total"),
    ("What Molbhav",  # the Settings card, "What Molbhav checks before acting" (FW36 retitle)
     ("Five checks in code, not instructions to a model, run before it acts. Molbhav. Built on Superlinked SIE."),
     None),
]


def spoken(text: str, f: dict) -> str:
    return text.replace("{po_total}", f["po_total_said"]).format(**f)


def plan(meta: dict, f: dict, duration: float) -> tuple[list[dict], list[str]]:
    t0, sq = meta["t0"], (meta.get("cut") or {}).get("squeezes") or []
    starts = {"start": 0.5}
    for ts, caption in meta["beats"]:  # timed to the cut when there is one: its sped-up waits move the beats earlier
        starts.setdefault(caption, V.to_out(ts - t0, sq))
    rows, problems = [], []
    for key, text, fact in LINES:
        hit = [c for c in starts if c == key or c.startswith(key)]
        if not hit:
            problems.append(f"no beat in this recording starts with {key!r}")
            continue
        rows.append({"beat": key, "start": starts[hit[0]], "text": text.format(**f), "said": spoken(text, f),
                     "fact": fact})
    rows.sort(key=lambda r: r["start"])
    for i, r in enumerate(rows):
        r["end"] = rows[i + 1]["start"] if i + 1 < len(rows) else duration
        r["words"] = len(r["said"].split())
        r["needs_s"] = round(r["words"] / WPS, 1)
        if r["needs_s"] > r["end"] - r["start"]:
            problems.append(f"{r['beat']!r}: {r['words']} words need {r['needs_s']} s, the beat is "
                            f"{r['end'] - r['start']:.1f} s")
        if len(re.findall(r"\d[\d,.]*", r["text"])) > 1:
            problems.append(f"{r['beat']!r}: more than one number")
    end = rows[-1]["start"] + rows[-1]["needs_s"] if rows else 0
    if end > CAP_S:
        problems.append(f"the narration ends at {end:.0f} s, over {CAP_S:.0f} s")
    return rows, problems


def clock(s: float, srt: bool = False) -> str:
    m, sec = divmod(max(s, 0), 60)
    if srt:
        h, m = divmod(int(m), 60)
        return f"{h:02d}:{m:02d}:{int(sec):02d},{round((sec % 1) * 1000) % 1000:03d}"
    return f"{int(m)}:{sec:04.1f}"


def render(rows, src, video: Path, duration: float, mp4: str = "draft.mp4") -> str:
    spoken_s = sum(r["needs_s"] for r in rows)
    out = ["# Narration for the finals video", "",
           (f"Generated by `demo/narration_finals.py` from `{_rel(video / 'meta.json')}` and its run folder; do not "
           "edit by hand. Re-run it on the final recording and the times follow the new beats."), "",
           (f"Video `{mp4}` {clock(duration)} long{' (long waits sped up and labelled on screen)' if mp4 != 'draft.mp4' else ''}; about {spoken_s:.0f} s of speech at {WPS:g} words a second, so there is "
           "room to breathe. Read each line when its beat starts; the bold word count is the budget, not a target."),
           "", "| # | from | to | say | words | needs |", "|---|---|---|---|---|---|"]
    for i, r in enumerate(rows, 1):
        say = r["text"] if r["said"] == r["text"] else f"{r['text']}<br>*say:* {r['said']}"
        out.append(f"| {i} | {clock(r['start'])} | {clock(r['end'])} | {say} | **{r['words']}** | {r['needs_s']} s |")
    used = {r["fact"] for r in rows if r["fact"]}
    out += ["", "Numbers spoken, and where each comes from:", ""]
    out += [f"- {k}: `{src[k]}`" for k in sorted(used)]
    out += ["", ("Recording tips: one take per line is fine; leave a second of silence at each cut. Names of "
            "suppliers are on screen, so the narration doesn't say them."), ""]
    return "\n".join(out)


def srt(rows) -> str:
    return "\n".join(f"{i}\n{clock(r['start'], True)} --> {clock(min(r['end'], r['start'] + r['needs_s'] + 0.6), True)}"
                     f"\n{r['text']}\n" for i, r in enumerate(rows, 1))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--video", default=str(VIDEO))
    ap.add_argument("--out", default=str(ROOT / "demo" / "narration-finals.md"))
    a = ap.parse_args(argv)
    video = Path(a.video)
    meta = json.loads((video / "meta.json").read_text(encoding="utf-8"))
    mp4 = video / (meta.get("cut") or {}).get("file", "draft.mp4")
    duration = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of",
                                     "csv=p=0", str(mp4)], capture_output=True, text=True, check=True).stdout)
    f, src = facts(meta, video)
    rows, problems = plan(meta, f, duration)
    Path(a.out).write_text(render(rows, src, video, duration, mp4.name), encoding="utf-8")
    (video / "narration.srt").write_text(srt(rows), encoding="utf-8")
    print(f"narration: {a.out} and {video / 'narration.srt'}")
    for p in problems:
        print("PROBLEM:", p)
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
