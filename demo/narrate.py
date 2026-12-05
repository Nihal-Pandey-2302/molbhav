#!/usr/bin/env python3
"""Step 1 of the video build: speak every beat of the storyboard, and compute the timeline from the audio.

Each beat's sentence (`say` in demo/storyboard.json, numbers filled from the run folders, the SIE session log and
eval's summaries by `molbhav.ui.timeline`) is spoken on its own by the engine named in the storyboard's `voice`
(see demo/tts.py). The clips are measured, and the timeline follows from their lengths: a beat starts when the
previous one ended plus a short gap. Nothing is stretched to fit a planned length. Each clip is then listened to
(demo/asr.py) so that a shot tied to a word of the sentence starts when that word is spoken.

Writes, under demo/out/:
  timeline.json   scenes, beats (start, end, sentence, shots), caption cues, chapters
  narration.wav   the whole voice track, 48 kHz stereo, at -16 LUFS with true peaks under -1 dBTP
  captions.srt, captions.vtt   the caption cues (each is the sentence being spoken)
  clips/<beat>.wav the single clips (deleted by demo/build.py when the video is done)

Usage:
  uv run python demo/narrate.py --text     # the sentences only, as shown and as given to the voice
  uv run python demo/narrate.py --script   # demo/out/recording-script.md: the lines for a person to read aloud
  nice -n 10 uv run python demo/narrate.py # speak, measure, schedule, mix
  nice -n 10 uv run python demo/narrate.py --engine recording   # the same from a person's reading in demo/out/voice/
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "demo"))
OUT = ROOT / "demo" / "out"


def _ff(*args: str) -> str:
    return subprocess.run(["ffmpeg", "-hide_banner", "-nostats", *args], capture_output=True, text=True,
                          check=True).stderr


def _levels(path: Path) -> dict:
    """Integrated loudness (LUFS) and true peak (dBTP) of an audio file, measured by ffmpeg's ebur128."""
    err = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-af", "ebur128=peak=true", "-f", "null", "-"],
                         capture_output=True, text=True, check=True).stderr
    tail = err[err.rfind("Summary:"):]
    return {"i": float(re.search(r"I:\s+(-?[\d.]+) LUFS", tail).group(1)), "tp": float(re.search(r"Peak:\s+(-?[\d.]+) dBFS", tail).group(1))}


def _master(track, out: Path, lufs: float, total_s: float, ceiling: float = -1.0) -> dict:
    """One gain for the whole track brings it to `lufs` (nothing pumps, nothing moves in time), and a look-ahead
    limiter on the 4x oversampled signal keeps true peaks under `ceiling` dBTP. Writes 48 kHz stereo."""
    import numpy as np
    import tts

    raw = out.with_name("narration-raw.wav")
    with wave.open(str(raw), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(tts.SR)
        w.writeframes((np.clip(track, -1, 1) * 32767).astype(np.int16).tobytes())
    before = _levels(raw)
    gain, limit = lufs - before["i"], 10 ** ((ceiling - 0.6) / 20)  # the limiter sits 0.6 dB under the ceiling
    for _ in range(4):
        _ff("-y", "-i", str(raw), "-af", f"volume={gain:.3f}dB,aresample={4 * tts.SR},alimiter=limit={limit:.4f}:attack=5:release=60:"
            f"level=disabled:latency=1,aresample={tts.SR}", "-ac", "2", "-ar", str(tts.SR), "-c:a", "pcm_s16le",
            "-t", f"{total_s:.6f}", str(out))
        after = _levels(out)
        if abs(after["i"] - lufs) <= 0.15:
            break
        gain += lufs - after["i"]  # the limiter took a little off: make it up
    raw.unlink()
    return {"input_i": before["i"], "input_tp": before["tp"], "gain_db": round(gain, 2), "output_i": after["i"],
            "output_tp": after["tp"], "ceiling_dbtp": ceiling}


def mix(tl: dict, clips: dict[str, dict], out: Path, lufs: float) -> dict:
    """Lay each clip at its beat's start on one track and master it."""
    import numpy as np
    import tts

    track = np.zeros(round(tl["total_s"] * tts.SR), dtype=np.float32)
    for b in tl["beats"]:
        with wave.open(clips[b["id"]]["path"]) as w:
            x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
        at = round(b["start"] * tts.SR)
        track[at:at + len(x)] += x[:len(track) - at]
    return _master(track, out, lufs, tl["total_s"])


def mix_take(tl: dict, src: Path, offset: float, out: Path, lufs: float) -> dict:
    """A person's reading kept as one take: the cleaned recording from `offset` seconds in, as long as the
    timeline, untouched in between. Only the head and the tail are trimmed: the track is silent until a third
    of a second before the first word and fades out after the last, so the noises of starting and stopping a
    recording stay out."""
    import numpy as np
    import tts

    with wave.open(str(src)) as w:
        x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
    n, a = round(tl["total_s"] * tts.SR), round(offset * tts.SR)
    track = np.zeros(n, dtype=np.float32)
    lo, hi = max(a, 0), min(a + n, len(x))
    track[lo - a:hi - a] = x[lo:hi]
    t = np.arange(n) / tts.SR
    first, last = tl["beats"][0]["start"], tl["beats"][-1]["end"]
    track *= np.clip((t - (first - 0.35)) / 0.25, 0.0, 1.0)  # in: over the quarter second that ends 0.1 s before the first word
    track *= np.clip(1.0 - (t - (last + 0.15)) / 0.5, 0.0, 1.0)  # out: over half a second, from just after the last word
    return _master(track, out, lufs, tl["total_s"])


def build(sb_path: Path, out: Path = OUT, voice: dict | None = None) -> dict:
    """Speak, measure, schedule, mix. `voice` overrides values of the storyboard's `voice` (for example the engine)."""
    import asr
    import tts

    from molbhav.ui import timeline as T

    bd = T.board(sb_path, engine=(voice or {}).get("engine"))
    bd["voice"] |= voice or {}
    v = bd["voice"]
    out.mkdir(parents=True, exist_ok=True)
    clips = tts.synth([{"id": b["id"], "say": b["say"], "text": b["text"], "said": b["said"], "scene": b["scene"]} for b in bd["beats"]],
                      out / "clips", v | {"asr_prompt": bd.get("asr_prompt", "")})
    # when each word is said, so that a shot tied to a word starts with that word: a recording comes with its
    # words (it was cut by them); a speech engine's clips are listened to
    heard = {b["id"]: clips[b["id"]]["words"] for b in bd["beats"] if "words" in clips[b["id"]]}
    if len(heard) < len(bd["beats"]) and v.get("align", "asr") == "asr":
        got = asr.words([Path(clips[b["id"]]["path"]) for b in bd["beats"]], prompt=bd.get("asr_prompt", ""),
                        cache_dir=tts.CACHE / "clips")
        heard = {b["id"]: got[clips[b["id"]]["path"]] for b in bd["beats"]}
    for b in bd["beats"]:
        if b["id"] in heard:
            clips[b["id"]]["anchors"] = asr.anchors(b["text"], heard[b["id"]])
    # a person's reading that is one continuous take stays as it is: every beat is where its sentence was said
    first = clips[bd["beats"][0]["id"]]
    take = None
    if first.get("take"):
        ids = [b["id"] for b in bd["beats"]]
        take = {"src": first["src"], "file": Path(first["src"]).name, "offset_s": round(first["cut_from"] - v.get("lead_s", 0.7), 3)}
        for i, k in enumerate(ids):
            c = clips[k]
            end = min(c["cut_to"], clips[ids[i + 1]]["cut_from"]) if i + 1 < len(ids) else c["cut_to"]
            c["at"], c["dur"] = round(c["cut_from"] - take["offset_s"], 3), round(end - c["cut_from"], 3)
    tl = T.schedule(bd, clips)
    words = sum(len(T.reading(b["text"], bd["read_aloud"]).split()) for b in bd["beats"])
    speech = sum(clips[b["id"]]["dur"] for b in bd["beats"])
    tl["speech"] = {"words": words, "seconds": round(speech, 2), "wpm": round(words / speech * 60, 1)}
    tl["asr_prompt"] = bd.get("asr_prompt", "")
    if take:
        tl["take"] = {k: take[k] for k in ("file", "offset_s")}
        tl["audio"] = mix_take(tl, Path(take["src"]), take["offset_s"], out / "narration.wav", v.get("lufs", -16))
    else:
        tl["audio"] = mix(tl, clips, out / "narration.wav", v.get("lufs", -16))
    (out / "timeline.json").write_text(json.dumps(tl, ensure_ascii=False, indent=1))
    (out / "captions.srt").write_text(T.srt(tl))
    (out / "captions.vtt").write_text(T.vtt(tl))
    lo, hi = tl["target_s"]
    print(f"{len(tl['beats'])} beats, {len(tl['captions'])} caption cues, {T.clock(tl['total_s'])} "
          f"({tl['total_s']:.2f} s; target {lo}-{hi} s: {'inside' if tl['in_target'] else 'OUTSIDE'}); "
          f"{tl['speech']['wpm']} words a minute; loudness {tl['audio']['output_i']} LUFS, peak {tl['audio']['output_tp']} dBTP")
    return tl


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--storyboard", default="demo/storyboard.json")
    ap.add_argument("--engine", help="use this voice engine instead of the storyboard's (kokoro, piper, command, recording)")
    ap.add_argument("--text", action="store_true", help="print the sentences only")
    ap.add_argument("--script", action="store_true",
                    help="write demo/out/recording-script.md: the narration for a person to read into a microphone")
    a = ap.parse_args()
    sb_path = ROOT / a.storyboard
    if a.text:
        from molbhav.ui import timeline as T

        for b in T.board(sb_path)["beats"]:
            print(f"[{b['id']}] {b['text']}" + (f"\n    voice: {b['say']}" if b["say"] != b["text"] else ""))
        return 0
    OUT.mkdir(parents=True, exist_ok=True)
    if a.script:
        from molbhav.ui import timeline as T

        bd = T.board(sb_path)
        (OUT / "recording-script.md").write_text(T.recording_script(bd, bd["read_aloud"], notes=bd["read_notes"]))
        print(OUT / "recording-script.md")
        return 0
    build(sb_path, voice={"engine": a.engine} if a.engine else None)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
