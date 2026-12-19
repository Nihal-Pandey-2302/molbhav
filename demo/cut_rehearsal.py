#!/usr/bin/env python3
"""Cuts the recorded judges' round (demo/rehearsal_round.py's take) into the video: moments at real speed with a
caption that says what happened, the stretches between them sped up, the Approve tap from the owner console.

Where the captions come from: the take's beats (round.json), which are the session's own events (judge_bots.watch:
the first time each kind of event appears) and the driver's own steps. A caption names the kind of moment, never a
figure: the figures on screen are the product's own, computed in code. Nothing is typed in by hand.

    uv run python demo/cut_rehearsal.py --take demo/out/f5-<date> [--target 180] [--out <take>/cut.mp4]
        [--moment "<round.json t>:stage|console:<caption>" ...] [--until <round.json t>]

Writes <out> and <out>.json (every segment: source, in/out, speed, caption).
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FONT = "/usr/share/fonts/truetype/inter-vf/InterVariable.ttf"
W, H = 1920, 1080

# beat -> (caption, recording) (first match wins). Each caption is a kind of moment, never a number. The console
# recording is used where the owner's screen says it best (the request, a hold for the owner, the round's close).
CAPTIONS = [
    (("owner", "started"), "The owner asks for what the site needs: the enquiry goes to every supplier, each in their language", "console"),
    (("owner", "round clock started"), "First reply in: the round clock starts", "stage"),
    (("agent", "message in photo"), "A rate-slip photo: SIE reads it", "stage"),
    (("agent", "message in voice"), "A voice note: SIE transcribes it, and the rate heard is read back before it counts", "stage"),
    (("agent", "message in pdf"), "A PDF quotation: SIE reads it", "stage"),
    (("agent", "message in text"), "Replies arrive in the supplier's own language", "stage"),
    (("agent", "flagged"), "An instruction hidden in a supplier message: ignored, and the owner is told", "stage"),
    (("agent", "blocked"), "The claim check stopped a draft before it was sent", "stage"),
    (("agent", "decision ask"), "Unclear quote: it asks instead of guessing", "stage"),
    (("agent", "message out counter"), "A counter-offer: every figure in it points to a record", "stage"),
    (("agent", "approval_needed"), "The best complete offer inside the owner's limits goes to the owner", "stage"),
    (("agent", "notice timebox_no_offer"), "Time is up with no complete offer inside the owner's limits: nothing is ordered", "console"),
    (("owner", "approved"), "The owner approves: the purchase order goes out", "console"),
    (("agent", "po_document"), "The purchase order, as approved", "stage"),
]


def caption(b: dict) -> tuple[str, str] | None:
    """(caption, recording) for a beat: the take's own --moment beats carry theirs."""
    if b.get("caption"):
        return b["caption"], b.get("src", "stage")
    for (who, what), text, src in CAPTIONS:
        if b.get("who") == who and str(b.get("what", "")).startswith(what):
            return text, src
    return None


def plan(beats: list[dict], length: float, target: float, pre: float = 1.5, hold: float = 6.0, step: float = 4.5) -> list[dict]:
    """Moments (first beat of each caption) at 1x for pre+hold seconds; the gaps between at one speed, chosen so the
    whole fits `target` (between 2x and 12x). The approval moments are taken from the console recording."""
    seen, moments = set(), []
    for b in beats:
        cs = caption(b)
        if cs and cs[0] not in seen:
            c, src = cs
            seen.add(c)
            moments.append({"t": max(0.0, float(b["t"]) - pre), "end": min(length, float(b["t"]) + hold), "caption": c, "src": src})
    merged: list[dict] = []
    for m in sorted(moments, key=lambda m: m["t"]):
        if merged and m["t"] < merged[-1]["end"]:  # overlapping: the later caption starts when the earlier one ends
            m = {**m, "t": merged[-1]["end"], "end": max(merged[-1]["end"] + step, m["end"])}
        merged.append(m)
    segs, cur = [], 0.0
    for m in merged:
        if m["t"] > cur + 0.5:
            segs.append({"src": "stage", "in": cur, "out": m["t"], "speed": None, "caption": None})
        segs.append({"src": m["src"], "in": m["t"], "out": min(length, m["end"]), "speed": 1.0, "caption": m["caption"]})
        cur = min(length, m["end"])
    if length > cur + 0.5:
        segs.append({"src": "stage", "in": cur, "out": length, "speed": None, "caption": None})
    real = sum(s["out"] - s["in"] for s in segs if s["speed"])
    gaps = sum(s["out"] - s["in"] for s in segs if not s["speed"])
    speed = round(min(12.0, max(2.0, gaps / max(1.0, target - real))) * 2) / 2 if gaps else 1.0  # to the half, as labelled
    for s in segs:
        if not s["speed"]:
            s["speed"], s["caption"] = speed, f"{speed:g}× faster"
    return [s for s in segs if s["out"] - s["in"] > 0.2]


def render(seg: dict, src: Path, out: Path, tmp: Path, i: int) -> None:
    txt = tmp / f"cap{i}.txt"
    txt.write_text(seg["caption"] or "", encoding="utf-8")
    fast = seg["speed"] != 1.0
    size = 34 if not fast else 26
    vf = (f"scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:color=0xF7F0E4,"
          f"setpts=PTS/{seg['speed']},fps=30")
    if seg["caption"]:
        vf += (f",drawbox=x=0:y=ih-{size * 3}:w=iw:h={size * 3}:color=0x1E2A44@0.88:t=fill,"
               f"drawtext=fontfile={FONT}:textfile={txt}:fontcolor=white:fontsize={size}:x=(w-tw)/2:y=h-{size * 2}")
    subprocess.run(["nice", "-n", "10", "ffmpeg", "-y", "-loglevel", "error", "-ss", f"{seg['in']:.2f}", "-to", f"{seg['out']:.2f}",
                    "-i", str(src), "-vf", vf, "-an", "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
                    str(out)], check=True)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--take", required=True, help="rehearsal_round's output folder (round.json, video/)")
    ap.add_argument("--target", type=float, default=180.0, help="seconds the cut should last, roughly")
    ap.add_argument("--out", default="")
    ap.add_argument("--moment", action="append", default=[], metavar="T:REC:CAPTION",
                    help="a moment the beats name only as a bot's step (T = that beat's time in round.json; REC = stage or "
                         "console), e.g. the bot's bluff; repeatable")
    ap.add_argument("--until", type=float, default=0.0, help="end the cut at this round.json time (0: the recording's end)")
    a = ap.parse_args(argv)
    take = Path(a.take)
    rnd = json.loads((take / "round.json").read_text())
    vids = {k: take / "video" / f"{k}.mp4" for k in ("stage", "console")}
    if not vids["stage"].exists():
        print("no stage recording in", take)
        return 2
    t_rec = next((b["t"] for b in rnd["beats"] if b.get("who") == "rec" and b.get("what") == "recording"), 0.0)
    extra = []
    for m in a.moment:
        t, rec, text = m.split(":", 2)
        extra.append({"t": float(t), "who": "take", "what": "moment", "caption": text, "src": rec})
    beats = sorted(({**b, "t": float(b["t"]) - t_rec} for b in rnd["beats"] + extra if float(b["t"]) >= t_rec),
                   key=lambda b: b["t"])
    probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(vids["stage"])],
                           capture_output=True, text=True, check=True)
    length = float(probe.stdout.strip())
    if a.until:
        length = min(length, a.until - t_rec)
    segs = plan(beats, length, a.target)
    for s in segs:
        if not vids[s["src"]].exists():
            s["src"] = "stage"
    out = Path(a.out) if a.out else take / "cut.mp4"
    tmp = Path(tempfile.mkdtemp(prefix="cut-"))
    try:
        parts = []
        for i, s in enumerate(segs):
            p = tmp / f"seg{i:03d}.mp4"
            render(s, vids[s["src"]], p, tmp, i)
            parts.append(p)
        lst = tmp / "list.txt"
        lst.write_text("".join(f"file '{p}'\n" for p in parts))
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy",
                        "-movflags", "+faststart", str(out)], check=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    dur = sum((s["out"] - s["in"]) / s["speed"] for s in segs)
    (out.with_suffix(".json")).write_text(json.dumps({"take": str(take), "run": rnd.get("run"), "seconds": round(dur, 1),
                                                      "segments": segs}, ensure_ascii=False, indent=1))
    print(f"wrote {out} ({dur:.0f} s, {len(segs)} segments)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
