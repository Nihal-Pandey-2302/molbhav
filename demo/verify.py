#!/usr/bin/env python3
"""Step 3 of the video build: check the finished video against the timeline it was built from.

Four checks, each on the encoded file itself (not on what the build intended):

1. Container: ffprobe must report one H.264 video stream of 2560x1440 at 30 fps in yuv420p and one AAC audio
   stream, with lengths equal within 0.1 s; the file must be under the size limit.
2. Sharpness: frames from every scene (still ones and ones in the middle of a scroll or a fade) are decoded
   from the video and compared with the lossless PNG they were encoded from. SSIM must be at least 0.98.
3. Voice against captions: the sound track is transcribed with word times (faster-whisper, see asr.py). For
   every caption cue, the words heard must be the cue's words, inside the cue's time window, and the first
   word must start within 0.6 s of the cue. For every shot that starts at a word inside a sentence, the
   picture must change within 0.6 s of the lead it was given.
4. Picture against voice: the table of checks the recorder made in the middle of every shot (ringed element
   present, fully in frame above the caption strip, type of at least 15 px, expected text in it, caption on
   screen equal to the sentence being spoken) must have no failure; and for every caption cue, every frame of
   its time span must have been recorded with that caption.

Writes demo/out/checks.json (everything) and demo/checks.md (the tables), and one decoded frame per beat to
demo/out/review/ for looking at. Exit code 1 if any check fails.

Usage: nice -n 10 uv run python demo/verify.py [--video demo/out/demo-final.mp4] [--no-asr]
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "demo"))
OUT = ROOT / "demo" / "out"

import itertools

from molbhav.ui import timeline as T

WIDTH, HEIGHT, MAX_BYTES = 2560, 1440, 95 * 1024 * 1024
MIN_SSIM, MAX_OFFSET, MIN_WORDS = 0.98, 0.6, 0.8
# a person's reading: the sentence as a whole must be recognisable; a few words may differ (worded differently on
# purpose, or an accent the recogniser spells its own way) without the cue failing
MIN_WORDS_READ = 0.5
SAME = "setparams=range=tv:colorspace=bt709"  # both sides tagged alike, so ffmpeg converts neither before comparing
TO_YUV = "scale=in_range=full:out_range=tv:out_color_matrix=bt709:flags=accurate_rnd+full_chroma_int,format=yuv420p"


def _run(cmd: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, check=True)


# ---------------------------------------------------------------- 1. container

def check_container(video: Path) -> dict:
    info = json.loads(_run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(video)]).stdout)
    vs = [s for s in info["streams"] if s["codec_type"] == "video"]
    au = [s for s in info["streams"] if s["codec_type"] == "audio"]
    v, a = (vs or [{}])[0], (au or [{}])[0]
    loud = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(video), "-map", "0:a:0", "-af",
                           "ebur128=peak=true", "-f", "null", "-"], capture_output=True, text=True, check=False).stderr
    tail = loud[loud.rfind("Summary:"):]
    lufs = re.search(r"I:\s+(-?[\d.]+) LUFS", tail)
    peak = re.search(r"Peak:\s+(-?[\d.]+) dBFS", tail)
    res = {
        "file": str(video.relative_to(ROOT)) if video.is_relative_to(ROOT) else str(video),
        "bytes": video.stat().st_size, "video_streams": len(vs), "audio_streams": len(au),
        "codec": v.get("codec_name"), "profile": v.get("profile"), "width": v.get("width"), "height": v.get("height"),
        "fps": v.get("r_frame_rate"), "avg_fps": v.get("avg_frame_rate"), "pix_fmt": v.get("pix_fmt"),
        "color": [v.get("color_range"), v.get("color_space"), v.get("color_primaries"), v.get("color_transfer")],
        "frames": int(v.get("nb_frames", 0)), "video_s": float(v.get("duration", 0)), "audio_s": float(a.get("duration", 0)),
        "duration_s": float(info["format"]["duration"]),
        "video_kbps": round(int(v.get("bit_rate", 0)) / 1000), "audio_kbps": round(int(a.get("bit_rate", 0)) / 1000),
        "audio_codec": a.get("codec_name"), "audio_rate": int(a.get("sample_rate", 0)), "audio_channels": a.get("channels"),
        "lufs": float(lufs.group(1)) if lufs else None, "peak_dbfs": float(peak.group(1)) if peak else None,
        "faststart": _faststart(video),
    }
    want = {
        "one video and one audio stream": res["video_streams"] == 1 and res["audio_streams"] == 1,
        f"{WIDTH}x{HEIGHT}": (res["width"], res["height"]) == (WIDTH, HEIGHT),
        "30 fps": res["fps"] == "30/1" and res["avg_fps"] == "30/1",
        "H.264 High, yuv420p": res["codec"] == "h264" and res["profile"] == "High" and res["pix_fmt"] == "yuv420p",
        "bt709 tags": res["color"] == ["tv", "bt709", "bt709", "bt709"],
        "video and audio lengths within 0.1 s": abs(res["video_s"] - res["audio_s"]) <= 0.1,
        "AAC, 48 kHz, stereo, at least 160 kb/s": res["audio_codec"] == "aac" and res["audio_rate"] == 48000
        and res["audio_channels"] == 2 and res["audio_kbps"] >= 160,
        "loudness within 1 LU of -16 LUFS": res["lufs"] is not None and abs(res["lufs"] + 16) <= 1.0,
        "true peak at or under -1 dBTP": res["peak_dbfs"] is not None and res["peak_dbfs"] <= -1.0,
        "under 95 MiB": res["bytes"] < MAX_BYTES,
        "moov atom first (faststart)": res["faststart"],
    }
    return res | {"checks": want, "ok": all(want.values())}


def _faststart(video: Path) -> bool:
    """True if the moov box comes before the media data."""
    with video.open("rb") as f:
        pos = 0
        while True:
            head = f.read(8)
            if len(head) < 8:
                return False
            size, kind = int.from_bytes(head[:4], "big"), head[4:]
            if kind == b"moov":
                return True
            if kind == b"mdat":
                return False
            if size == 1:
                size = int.from_bytes(f.read(8), "big")
            if size < 8:
                return False
            pos += size
            f.seek(pos)


# ---------------------------------------------------------------- 2. sharpness

def pick_frames(tl: dict, names: list[str], checks: list[dict]) -> list[dict]:
    """Frames to compare, from every scene: three still ones (the recorder's check frames of the first, middle
    and last beat), and up to two in motion (the middle of the scene's longest run of changing frames, and the
    middle of its fade-in)."""
    out = []
    for sc in tl["scenes"]:
        f0, f1 = T.frame(sc["start"]), min(T.frame(sc["end"]), len(names))
        mine = [c for c in checks if c["beat"].startswith(sc["id"] + "-")]
        for c in {id(x): x for x in (mine[0], mine[len(mine) // 2], mine[-1])}.values() if mine else []:
            out.append({"frame": c["frame"], "scene": sc["id"], "kind": f"still, {c['beat']} shot {c['shot']}"})
        best, run = (0, f0), 0
        for f in range(f0 + 10, f1 - 8):  # past the fade-in, before the fade-out
            run = run + 1 if names[f] != names[f - 1] else 0
            if run > best[0]:
                best = (run, f)
        if best[0] >= 4:
            out.append({"frame": best[1] - best[0] // 2, "scene": sc["id"], "kind": f"moving ({best[0]} changing frames)"})
        out.append({"frame": f0 + 3, "scene": sc["id"], "kind": "fading in"})
    return out


def ssim(video: Path, f: int, png: Path, fps: int) -> dict:
    """SSIM of video frame `f` against the PNG it was encoded from (converted to the video's pixel format).
    The frame is first decoded on its own (an accurate seek gives exactly frame f), then compared: comparing
    while seeking lets the filter pair the PNG with a neighbouring frame, which matters in the middle of a scroll."""
    t = max(0.0, (f - 0.5) / fps)
    with tempfile.TemporaryDirectory(prefix="ssim-") as tmp:
        one = Path(tmp) / "frame.y4m"
        _run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.6f}", "-i", str(video), "-frames:v", "1", "-pix_fmt", "yuv420p",
              "-f", "yuv4mpegpipe", str(one)])
        err = _run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(one), "-i", str(png), "-lavfi",
                    f"[1:v]{TO_YUV},{SAME}[ref];[0:v]{SAME}[got];[got][ref]ssim", "-frames:v", "1", "-f", "null", "-"]).stderr
    m = re.search(r"SSIM Y:([\d.]+).*?U:([\d.]+).*?V:([\d.]+).*?All:([\d.]+)", err)
    if not m:
        raise SystemExit(f"no SSIM for frame {f}:\n{err[-600:]}")
    y, u, v, al = (float(x) for x in m.groups())
    return {"y": y, "u": u, "v": v, "all": al}


def check_sharpness(video: Path, tl: dict, frames_dir: Path, names: list[str], checks: list[dict]) -> dict:
    rows = []
    for p in pick_frames(tl, names, checks):
        s = ssim(video, p["frame"], frames_dir / names[p["frame"]], tl["fps"])
        rows.append(p | {"t": round(p["frame"] / tl["fps"], 3), "png": names[p["frame"]]} | s)
    low = min(rows, key=lambda r: r["all"])
    return {"frames": rows, "n": len(rows), "scenes": sorted({r["scene"] for r in rows}), "min": low["all"],
            "min_y": min(r["y"] for r in rows), "min_at": low["frame"], "threshold": MIN_SSIM,
            "ok": len(rows) >= 12 and len({r["scene"] for r in rows}) == len(tl["scenes"]) and low["all"] >= MIN_SSIM
            and min(r["y"] for r in rows) >= MIN_SSIM}


# ---------------------------------------------------------------- 3. voice against captions

def _onsets(wav: Path, heard: list[dict]) -> None:
    """Move a word's start to where its sound begins. The recogniser's word ends are good, its starts are not: it
    gives the silence before a word, and often the dying end of the word before, to the word. So within the
    word's span the sound is split at silences of 0.15 s or more (shorter ones are inside a word), and the word
    starts with the last piece."""
    import numpy as np

    with wave.open(str(wav)) as w:
        sr = w.getframerate()
        x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float64) / 32768
    hop = sr // 100
    n = len(x) // hop
    env = np.sqrt((x[:n * hop].reshape(n, hop) ** 2).mean(axis=1))
    # sound: above 3 % of the speech level and above three times the room's own level
    loud = env > max(0.004, 0.03 * float(np.percentile(env, 98)), 3.0 * float(np.percentile(env, 10)))
    for h in heard:
        a, b = int(h["s"] * 100), min(int(h["e"] * 100), n - 1)
        h["s_raw"] = h["s"]
        idx = np.flatnonzero(loud[a:b + 1])
        if not idx.size:
            continue
        breaks = np.flatnonzero(np.diff(idx) >= 15)
        first = int(idx[breaks[-1] + 1]) if breaks.size else int(idx[0])
        if first > 0:
            h["s"] = round((a + first) / 100, 3)


def _spoken_with(heard: list[dict], owner: dict[int, int]) -> dict[int, int]:
    """Every heard word gets a sentence word: `owner` has the words the alignment paired; a word that is in no
    sentence belongs to the sentence it was spoken with, so a run of such words between two paired words is
    divided at its longest pause."""
    out, paired = dict(owner), sorted(owner)
    if not paired:
        return out
    for left, right in zip([None, *paired], [*paired, None], strict=True):
        run = list(range(0 if left is None else left + 1, len(heard) if right is None else right))
        if not run:
            continue
        if left is None or right is None:
            out |= dict.fromkeys(run, owner[right if left is None else left])
            continue
        seq = [left, *run, right]
        gaps = [heard[b]["s"] - heard[a]["e"] for a, b in itertools.pairwise(seq)]
        cut = max(range(len(gaps)), key=gaps.__getitem__)
        out |= {i: owner[left] if j <= cut else owner[right] for j, i in enumerate(run, 1)}
    return out


def _caption_tokens(b: dict) -> list[dict]:
    """The words of a beat's caption, each with the cue it is shown in."""
    import asr

    edges, pos = [], 0
    for c in b["cues"]:
        pos += len(" ".join(c["lines"])) + 1
        edges.append(pos)
    return [t | {"beat": b["id"], "cue": next(i for i, e in enumerate(edges) if t["i"] < e),
                 "n": len(t["units"]), "same": 0, "close": 0, "s": None, "e": None, "heard": []} for t in asr.tokens(b["text"])]


def _pair(toks: list[dict], words: list[dict]) -> tuple[dict[int, int], int]:
    """Align caption words with heard words; a caption word heard as itself or as a like-sounding spelling gets
    its time. Returns which caption word each paired heard word went to, and how many heard units had no place."""
    import asr

    exp = [(u, k) for k, t in enumerate(toks) for u in t["units"]]
    hrd = [(u, k) for k, w in enumerate(words) for u in asr.units(w["w"])]
    owner, extra = {}, 0
    for a, h, kind in asr.align([u for u, _ in exp], [u for u, _ in hrd]):
        if a is None:
            extra += 1
            continue
        if h is None:
            continue
        t, w = toks[exp[a][1]], words[hrd[h][1]]
        owner.setdefault(hrd[h][1], exp[a][1])
        if kind in ("same", "close"):
            t[kind] += 1
            t["s"] = w["s"] if t["s"] is None else min(t["s"], w["s"])
            t["e"] = w["e"] if t["e"] is None else max(t["e"], w["e"])
        if w["w"] not in t["heard"]:
            t["heard"].append(w["w"])
    return owner, extra


def _cue_row(b: dict, k: int, c: dict, ts: list[dict], said: list[dict] | None, min_words: float) -> dict:
    """One cue against the voice. `ts` are its caption words; `said`, for a person's reading, the words spoken
    in it (the sentence as a whole: its first word as spoken starts it, in the caption or not)."""
    n = sum(t["n"] for t in ts)
    same, close = sum(t["same"] for t in ts), sum(t["close"] for t in ts)
    timed = [t for t in ts if t["s"] is not None]
    if said is None:
        first = ts[0]["s"] if ts and ts[0]["s"] is not None else None
        heard, word = " ".join(w for t in ts for w in t["heard"]), ts[0]["text"] if ts else ""
        lo, hi = min((t["s"] for t in timed), default=None), max((t["e"] for t in timed), default=None)
    else:
        first = said[0]["s"] if said else None
        heard, word = " ".join(h["w"] for h in said), said[0]["w"] if said else ""
        lo, hi = first, max((h["e"] for h in said), default=None)
    row = {"beat": b["id"], "cue": k + 1, "start": c["start"], "end": c["end"], "text": " ".join(c["lines"]), "heard": heard,
           "units": n, "same": same, "close": close, "share": round((same + close) / n, 3) if n else 1.0,
           "first_word": word, "first_heard_at": first, "offset": round(first - c["start"], 3) if first is not None else None,
           "heard_from": lo, "heard_to": hi}
    row["in_window"] = lo is not None and lo >= c["start"] - MAX_OFFSET and hi <= c["end"] + MAX_OFFSET
    row["ok"] = bool(row["share"] >= min_words and row["in_window"] and first is not None and abs(row["offset"]) <= MAX_OFFSET)
    return row


def _shot_rows(b: dict, toks: list[dict], lead: float) -> list[dict]:
    rows = []
    for j, sh in enumerate(b["shots"]):
        if not sh.get("at"):
            continue
        at = T._find(b["text"], sh["at"])
        t = next((t for t in toks if t["i"] == at), None)
        s = t["s"] if t else None
        row = {"beat": b["id"], "shot": j + 1, "word": sh["at"].partition("#")[0], "shot_start": sh["start"],
               "placed": sh.get("placed", ""), "word_heard_at": s,
               "picture_leads_by": round(s - sh["start"], 3) if s is not None else None, "wanted_lead": lead}
        row["ok"] = s is not None and abs(row["picture_leads_by"] - lead) <= MAX_OFFSET
        rows.append(row)
    return rows


def _rows_engine(tl: dict, heard: list[dict]) -> tuple[list[dict], list[dict], list[dict], int]:
    """A speech engine says the captions word for word: one alignment of all caption words with all heard words."""
    toks = [t for b in tl["beats"] for t in _caption_tokens(b)]
    _, extra = _pair(toks, heard)
    cues, shots = [], []
    for b in tl["beats"]:
        mine = [t for t in toks if t["beat"] == b["id"]]
        cues += [_cue_row(b, k, c, [t for t in mine if t["cue"] == k], None, MIN_WORDS) for k, c in enumerate(b["cues"])]
        shots += _shot_rows(b, mine, tl["voice"].get("cue_lead_s", 0.2))
    return cues, shots, toks, extra


def _rows_reading(tl: dict, heard: list[dict]) -> tuple[list[dict], list[dict], list[dict], int]:
    """A person's reading follows the captions sentence by sentence, not always word for word. First every heard
    word is given to a sentence: the whole reading is aligned with the sentences as the timeline says they were
    spoken (`said` where the wording differs from the caption), and a word that is in none goes with the sentence
    it was spoken with. Then each caption is compared with the words spoken in its sentence."""
    import asr

    spoken = [t | {"beat": bi} for bi, b in enumerate(tl["beats"]) for t in asr.tokens(b.get("said") or b["text"])]
    owner, extra = _pair([t | {"same": 0, "close": 0, "s": None, "e": None, "heard": []} for t in spoken], heard)
    in_beat: dict[int, list[dict]] = {}
    for i, k in sorted(_spoken_with(heard, owner).items()):
        in_beat.setdefault(spoken[k]["beat"], []).append(heard[i])
    cues, shots, toks = [], [], []
    for bi, b in enumerate(tl["beats"]):
        words, mine = in_beat.get(bi, []), _caption_tokens(b)
        paired, _ = _pair(mine, words)
        # a word the caption does not have is in the cue of the next word that has one (a word put in front of a
        # sentence belongs to it); after the last such word, in the last cue reached
        cue_of, nxt = [0] * len(words), None
        for i in reversed(range(len(words))):
            nxt = mine[paired[i]]["cue"] if i in paired else nxt
            cue_of[i] = nxt
        last = 0
        for i in range(len(words)):
            last = cue_of[i] = last if cue_of[i] is None else cue_of[i]
        cues += [_cue_row(b, k, c, [t for t in mine if t["cue"] == k], [w for w, q in zip(words, cue_of, strict=True) if q == k],
                          MIN_WORDS_READ) for k, c in enumerate(b["cues"])]
        shots += _shot_rows(b, mine, tl["voice"].get("cue_lead_s", 0.2))
        toks += mine
    return cues, shots, toks, extra


def check_voice(video: Path, tl: dict, prompt: str) -> dict:
    import asr

    # a person's reading is listened to with the model it was cut with; a speech engine's with the small one
    reading = tl["voice"]["engine"] == "recording"
    model = tl["voice"].get("asr_model", "medium.en") if reading else asr.MODEL
    with tempfile.TemporaryDirectory(prefix="verify-") as tmp:
        wav = Path(tmp) / "audio.wav"
        _run(["ffmpeg", "-v", "error", "-y", "-i", str(video), "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(wav)])
        heard = asr.words([wav], prompt=prompt, model=model)[str(wav)]
        _onsets(wav, heard)
    cues, shots, toks, extra = (_rows_reading if reading else _rows_engine)(tl, heard)
    timed = [c for c in cues if c["offset"] is not None]
    worst = max(timed, key=lambda c: abs(c["offset"])) if timed else None
    timed_shots = [s for s in shots if s["picture_leads_by"] is not None]
    worst_shot = max(timed_shots, key=lambda s: abs(s["picture_leads_by"] - s["wanted_lead"])) if timed_shots else None
    return {"model": model, "words_heard": len(heard), "units_expected": sum(t["n"] for t in toks), "units_extra": extra,
            "units_same": sum(t["same"] for t in toks), "units_close": sum(t["close"] for t in toks),
            "cues": cues, "shots": shots, "failed_cues": [f"{c['beat']}/{c['cue']}" for c in cues if not c["ok"]],
            "failed_shots": [f"{s['beat']}/{s['shot']}" for s in shots if not s["ok"]],
            "worst_offset": worst["offset"] if worst else None, "worst_offset_at": f"{worst['beat']}/{worst['cue']}" if worst else None,
            "worst_shot_error": round(worst_shot["picture_leads_by"] - worst_shot["wanted_lead"], 3) if worst_shot else None,
            "worst_shot_at": f"{worst_shot['beat']}/{worst_shot['shot']}" if worst_shot else None,
            "max_offset": MAX_OFFSET, "min_words": MIN_WORDS_READ if reading else MIN_WORDS, "reading": reading,
            "worded_differently": [{"beat": b["id"], "caption": b["text"], "said": b["said"]} for b in tl["beats"] if b.get("said")],
            "ok": all(c["ok"] for c in cues) and all(s["ok"] for s in shots)}


# ---------------------------------------------------------------- 4. picture against voice

def check_picture(tl: dict, checks: list[dict], caps: list[int] | None) -> dict:
    want = {(b["id"], k + 1) for b in tl["beats"] for k in range(len(b["shots"]))}
    got = {(c["beat"], c["shot"]) for c in checks}
    bad_caps = []
    if caps is not None:
        for i, c in enumerate(tl["captions"]):
            a, b = T.frame(c["start"]), T.frame(c["end"])
            if any(caps[f] != i for f in range(a, min(b, len(caps)))):
                bad_caps.append(i + 1)
        blank = sum(1 for f, k in enumerate(caps) if k == -2 or (k >= 0 and not (
            T.frame(tl["captions"][k]["start"]) <= f < T.frame(tl["captions"][k]["end"]))))
    else:
        blank = None
    return {"shots": len(checks), "passed": sum(c["ok"] for c in checks), "missing": sorted(f"{b}/{k}" for b, k in want - got),
            "failed": [f"{c['beat']}/{c['shot']}: {'; '.join(c['problems'])}" for c in checks if not c["ok"]],
            "min_type_px": min((t["font"] for c in checks for t in c["targets"]), default=None),
            "caption_frames_checked": caps is not None, "cues_with_a_wrong_frame": bad_caps, "frames_with_a_stale_caption": blank,
            "ok": bool(checks) and all(c["ok"] for c in checks) and not (want - got) and not bad_caps and not blank}


# ---------------------------------------------------------------- frames to look at

def review_frames(video: Path, tl: dict, checks: list[dict], out: Path) -> list[str]:
    """One decoded frame per beat (its first shot's check frame), as PNG at the video's own size."""
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("*.png"):
        old.unlink()
    made = []
    for b in tl["beats"]:
        c = next((c for c in checks if c["beat"] == b["id"]), None)
        f = c["frame"] if c else T.frame((b["start"] + b["end"]) / 2)
        dst = out / f"{b['id']}.png"
        _run(["ffmpeg", "-v", "error", "-y", "-ss", f"{max(0.0, (f - 0.5) / tl['fps']):.6f}", "-i", str(video), "-frames:v", "1",
              "-vf", "scale=in_color_matrix=bt709:in_range=tv:out_range=full:flags=accurate_rnd+full_chroma_int,format=rgb24", str(dst)])
        made.append(str(dst.relative_to(ROOT)))
    return made


# ---------------------------------------------------------------- report

def _cell(x) -> str:
    return str(x).replace("|", "\\|").replace("\n", " ")


def report_md(res: dict, tl: dict, checks: list[dict]) -> str:
    c, s, v, p = res["container"], res.get("sharpness"), res.get("voice"), res["picture"]
    yes = lambda ok: "pass" if ok else "FAIL"
    L = ["# Checks on demo/demo-final.mp4", "",
         "Written by `demo/verify.py` from the encoded file; do not edit. Details in `demo/out/checks.json` after a build.", "",
         "| check | result |", "|---|---|",
         (f"| 1. container | {yes(c['ok'])}: {c['width']}x{c['height']}, {c['fps']} fps, {c['codec']} {c['profile']}, {c['pix_fmt']}, "
         f"{T.clock(c['duration_s'])} ({c['duration_s']:.2f} s), video {c['video_kbps']} kb/s, audio {c['audio_codec']} {c['audio_kbps']} kb/s "
         f"{c['audio_rate']} Hz {c['audio_channels']} ch, {c['lufs']} LUFS, true peak {c['peak_dbfs']} dBTP, {c['bytes'] / 1e6:.1f} MB |")]
    if s:
        L.append(f"| 2. sharpness | {yes(s['ok'])}: {s['n']} frames from {len(s['scenes'])} scenes against their source PNGs, "
                 f"lowest SSIM {s['min']:.4f} (luma {s['min_y']:.4f}) at frame {s['min_at']}; threshold {s['threshold']} |")
    else:
        L.append("| 2. sharpness | not run (source frames not kept) |")
    if v:
        L.append(f"| 3. voice against captions | {yes(v['ok'])}: {len(v['cues'])} cues, {len(v['failed_cues'])} failed; worst caption-to-voice "
                 f"offset {v['worst_offset']:+.3f} s ({v['worst_offset_at']}); {len(v['shots'])} shots tied to a word, {len(v['failed_shots'])} failed, "
                 f"worst error {v['worst_shot_error']:+.3f} s ({v['worst_shot_at']}); limit {v['max_offset']} s; "
                 f"{v['units_same'] + v['units_close']} of {v['units_expected']} word units recognised (faster-whisper {v['model']}) |")
    else:
        L.append("| 3. voice against captions | not run |")
    L += [(f"| 4. picture against voice | {yes(p['ok'])}: {p['passed']} of {p['shots']} shots pass, smallest highlighted type {p['min_type_px']} px; "
          f"caption frames: {len(p['cues_with_a_wrong_frame'])} cues with a wrong frame, {p['frames_with_a_stale_caption']} stale frames |"), ""]
    L += ["## 1. Container", "", "| requirement | met |", "|---|---|"] + [f"| {k} | {yes(ok)} |" for k, ok in c["checks"].items()] + [""]
    if s:
        L += ["## 2. Sharpness", "", ("Each frame is decoded from the video and compared with the PNG it was encoded from "
              "(the PNG converted to the video's pixel format)."), "", "| frame | time | scene | kind | SSIM all | SSIM luma |", "|---|---|---|---|---|---|"]
        L += [f"| {r['frame']} | {T.clock(r['t'])} | {r['scene']} | {r['kind']} | {r['all']:.4f} | {r['y']:.4f} |" for r in s["frames"]] + [""]
    if v:
        L += ["## 3. Voice against captions", ""]
        if v.get("reading"):
            L += [("The narration is the author's own reading, kept as one take. The captions are the scripted sentences; the "
                   "author worded a few of them a little differently when speaking, on purpose. So each cue is matched to the "
                   "speech as a whole sentence: *offset* is when the first word of the sentence as spoken is heard in the video's "
                   "sound track (a word the author put in front counts), minus the cue's start. *words* is the share of the "
                   "caption's word units (numbers as words, initialisms as letters) that the recogniser heard as the same or a "
                   f"like-sounding spelling; a cue fails on wording only under {v['min_words']:.0%}, that is when the sentence "
                   "heard is not the caption's sentence. *heard* is the recogniser's spelling of what was said, accent and all."), ""]
            if v.get("worded_differently"):
                L += [("Sentences the author worded differently from the caption, as the speech recogniser heard them (the storyboard's "
                       "`read`; used only to time the cue). Information, not defects:"), "",
                      "| beat | caption | as spoken |", "|---|---|---|"]
                L += [f"| {w['beat']} | {_cell(w['caption'])} | {_cell(w['said'])} |" for w in v["worded_differently"]] + [""]
        else:
            L += [("*offset* is when the cue's first word is heard in the video's sound track, minus the cue's start. *words* is the "
                   "share of the cue's word units (numbers as words, initialisms as letters) that were recognised as the same or as a "
                   "like-sounding spelling."), ""]
        L += [
              "| cue | start | end | caption | heard | words | offset s | pass |", "|---|---|---|---|---|---|---|---|"]
        L += [f"| {r['beat']}/{r['cue']} | {T.clock(r['start'])} | {T.clock(r['end'])} | {_cell(r['text'])} | {_cell(r['heard'])} | "
              f"{r['share']:.0%} | {'' if r['offset'] is None else format(r['offset'], '+.3f')} | {yes(r['ok'])} |" for r in v["cues"]]
        L += ["", "Shots that start at a word inside a sentence. The picture is meant to change *wanted* seconds before the word.", "",
              "| shot | word | picture changes | word heard | picture leads by s | wanted s | placed | pass |", "|---|---|---|---|---|---|---|---|"]
        L += [f"| {r['beat']}/{r['shot']} | {_cell(r['word'])} | {T.clock(r['shot_start'])} | "
              f"{'' if r['word_heard_at'] is None else T.clock(r['word_heard_at'])} | "
              f"{'' if r['picture_leads_by'] is None else format(r['picture_leads_by'], '+.3f')} | {r['wanted_lead']} | {r['placed']} | {yes(r['ok'])} |"
              for r in v["shots"]] + [""]
    L += ["## 4. Picture against voice", "",
          ("One row per shot, checked by the recorder in the page at the frame given: the highlighted element exists, lies fully "
          "inside the frame above the caption strip, is set in at least 15 px, contains the *expect* strings, and the caption on "
          "screen is the sentence being spoken."), "",
          "| beat/shot | start | end | sentence | highlighted | expect | checked at | pass |", "|---|---|---|---|---|---|---|---|"]
    beats = {b["id"]: b for b in tl["beats"]}
    for r in checks:
        sh = beats[r["beat"]]["shots"][r["shot"] - 1]
        L.append(f"| {r['beat']}/{r['shot']} | {T.clock(sh['start'])} | {T.clock(sh['end'])} | {_cell(r['text'])} | "
                 f"{_cell('; '.join(r['hl']))} | {_cell('; '.join(r['expect']))} | {T.clock(r['t'])} | {yes(r['ok'])} |")
    return "\n".join(L) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", default="demo/out/demo-final.mp4")
    ap.add_argument("--no-asr", action="store_true", help="skip check 3 (needs the speech recogniser)")
    ap.add_argument("--no-review", action="store_true", help="do not write demo/out/review/")
    a = ap.parse_args()
    video = ROOT / a.video
    tl = json.loads((OUT / "timeline.json").read_text())
    checks = json.loads((OUT / "picture-checks.json").read_text())
    fr = json.loads((OUT / "frames.json").read_text()) if (OUT / "frames.json").exists() else {}
    res: dict = {"container": check_container(video)}
    print(f"1. container: {'pass' if res['container']['ok'] else 'FAIL'}", flush=True)
    if abs(res["container"]["duration_s"] - tl["total_s"]) > 0.1:
        res["container"]["ok"] = False
        res["container"]["checks"]["as long as the timeline"] = False
    if fr and (OUT / "frames").is_dir():
        res["sharpness"] = check_sharpness(video, tl, OUT / "frames", fr["frames"], checks)
        print(f"2. sharpness: {'pass' if res['sharpness']['ok'] else 'FAIL'} (lowest SSIM {res['sharpness']['min']:.4f} over "
              f"{res['sharpness']['n']} frames)", flush=True)
    if not a.no_asr:
        res["voice"] = check_voice(video, tl, tl.get("asr_prompt", ""))
        v = res["voice"]
        print(f"3. voice against captions: {'pass' if v['ok'] else 'FAIL'} (worst offset {v['worst_offset']} s at {v['worst_offset_at']}; "
              f"failed cues {v['failed_cues']}; failed shots {v['failed_shots']})", flush=True)
    res["picture"] = check_picture(tl, checks, fr.get("caps"))
    print(f"4. picture against voice: {'pass' if res['picture']['ok'] else 'FAIL'} ({res['picture']['passed']} of {res['picture']['shots']} shots)", flush=True)
    if not a.no_review:
        res["review"] = review_frames(video, tl, checks, OUT / "review")
    res["ok"] = all(res[k]["ok"] for k in ("container", "sharpness", "voice", "picture") if k in res)
    res["complete"] = all(k in res for k in ("container", "sharpness", "voice", "picture"))
    (OUT / "checks.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
    (ROOT / "demo" / "checks.md").write_text(report_md(res, tl, checks))
    print(f"demo/checks.md written; all checks {'pass' if res['ok'] else 'FAIL'}" + ("" if res["complete"] else " (some not run)"))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
