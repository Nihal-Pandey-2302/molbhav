#!/usr/bin/env python3
"""The narration from a person's own recording (voice engine `recording`, see tts.py).

The reader reads the lines of demo/out/recording-script.md (uv run python demo/narrate.py --script) at their own
pace, on a phone or a laptop, for example while playing an earlier build of the video and reading its captions.
The audio goes to demo/out/voice/: a single file for everything, or one file per scene, in any format ffmpeg
reads. A line that went wrong is simply said again, whole; a line can also be redone later in a new file. Files
are taken in the order they were written, and of every line the last complete take is kept. Nothing relies on
the reading having kept anybody's timing: every line is found by its words.

What happens to the files:

1. Clean (ffmpeg, gently): high-pass at 80 Hz, light broadband noise reduction, the file brought to a common
   loudness, then a soft gate that lowers (never mutes) breaths and clicks between words, de-essing and light
   compression. The final level (-16 LUFS, peaks under -1 dBTP) is set once, on the whole track, by narrate.py.
2. Listen: faster-whisper with word times (asr.py; the model is `voice.asr_model`, medium.en unless set).
3. Align: every place where a line was said is found in the heard words (`find_takes`), and the last complete
   take is chosen (`choose`, `assign`). A line whose words were not recognised at all, but which was plainly
   said between its two neighbours, is placed there (`rescue`) and flagged. When every line is there once and in
   order, the whole reading is aligned to the whole script in one pass (`follow`), so a word between two lines
   goes to the line it belongs to. A line never said, said with words missing, changed or repeated, or heard
   with a word different from the script, is reported (demo/out/voice/report.md) with what was heard instead.
   The sentence looked for is the scripted one, or the storyboard's `read` wording where the reader is known to
   have said it differently on purpose.
4. Cut, in one of two ways:
   - One take (every line said once, in order, in one file; `voice.keep_take`, on by default): nothing inside
     the reading is cut, moved or shortened. Each line only gets its times, from the silence before its first
     word to the silence after its last (`edges`: the recogniser's word times are only a guide there), and
     narrate.py lays the cleaned recording under the video as it is; the timeline follows the reading.
   - Otherwise each chosen take is cut out at those silences with short handles; pauses inside it longer than
     0.9 s are shortened to 0.6 s; the ends are faded; the clips are brought to the same speech level (within
     4 dB). Retakes and everything between the lines are left out.

The result is one clip per line with the times of its words, exactly what a speech engine gives; the timeline,
captions and shots are then built the same way. Captions show the line as scripted, never what was heard.
"""

from __future__ import annotations

import itertools
import json
import re
import subprocess
import sys
import wave
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import asr

SR = 48000
EXTS = {".m4a", ".ogg", ".oga", ".opus", ".wav", ".webm", ".mp3", ".aac", ".flac", ".mp4", ".mkv", ".mov", ".3gp", ".amr", ".wma"}
HIGHPASS = "highpass=f=80"
# noise reduction: the room's own noise is measured where the recording is quietest (NOISE_S seconds of it are put in
# front of the audio, the filter learns its profile from them, and they are cut off again), then reduced by NR_DB
NOISE_S, NR_DB = 0.5, 10
# a soft gate lowers (never mutes) what is left between words, by at most GATE_RANGE; its threshold sits GATE_OVER_DB
# above the measured room level
GATE_OVER_DB, GATE_RANGE = 6.0, 0.4
POST = ("agate=threshold={gate:.4f}:ratio=2:range={range}:attack=8:release=160,deesser=i=0.3,"
        "acompressor=threshold=-20dB:ratio=2:attack=15:release=200:knee=6:makeup=1,"
        "alimiter=limit=0.7:attack=5:release=60:level=disabled")
FILE_LUFS = -20.0
COMPLETE, PARTIAL = 0.85, 0.6
MAX_PAUSE, KEEP_PAUSE = 0.9, 0.6
LEVEL_DB = 4.0
FILLERS = {"and", "um", "uh", "er", "erm", "hmm", "mm"}


# ---------------------------------------------------------------- finding the takes (plain Python, tested)

@lru_cache(maxsize=200_000)
def _sub(a: str, b: str) -> float:
    return 0.0 if a == b else 0.35 if asr._close(a, b) else 0.9  # a misheard word is paired, not dropped


def find_takes(text: str, heard: list[dict], soft: frozenset[str] = frozenset(), partial: float = PARTIAL) -> list[dict]:
    """Every place in `heard` ([{"w", "s", "e"}, ...]) where the sentence `text` was said, wholly or in part.

    Returns, in order of time, [{"a", "b": first and last heard word (indices), "s", "e": seconds, "share": the
    part of the sentence's words that were heard there, "extra": heard words inside the take that are not the
    sentence's ("and", "um" and the like not counted), "complete": bool, "exact": bool, "said": the heard
    words}]. Words in `soft` (names a recogniser often misspells) do not count against a take when they are not
    recognised. A take is complete when at least 85 % of the counted words are there, including the first and
    the last, and no more than two words (or 15 %) were said in between that are not in the sentence (a stumble
    repeated inside the take). It is exact when every counted word is there and nothing was said in between."""
    exp = [u for t in asr.tokens(text) for u in t["units"]]
    hrd = [(u, k) for k, w in enumerate(heard) for u in asr.units(w["w"])]
    n, m = len(exp), len(hrd)
    if not n or not m:
        return []
    # the sentence against any stretch of the heard words: starting anywhere costs nothing
    cost = [[0.0] * (m + 1)]
    for i in range(1, n + 1):
        prev, e = cost[i - 1], exp[i - 1]
        row = [float(i)] + [0.0] * m
        for j in range(1, m + 1):
            row[j] = min(prev[j - 1] + _sub(e, hrd[j - 1][0]), prev[j] + 1.0, row[j - 1] + 1.0)
        cost.append(row)
    counted = [k for k, u in enumerate(exp) if u not in soft]
    if len(counted) < 3:
        counted = list(range(n))
    limit = (1 - partial) * n + 1
    found: list[dict] = []
    for j in sorted(range(1, m + 1), key=lambda j: (cost[n][j], -j)):
        if cost[n][j] > limit:
            break
        i, k, ok, same, pairs = n, j, set(), set(), []  # walk back to where this stretch starts
        while i:
            s = _sub(exp[i - 1], hrd[k - 1][0]) if k else 9.0
            if k and abs(cost[i][k] - (cost[i - 1][k - 1] + s)) < 1e-9:
                if s < 0.9:
                    ok.add(i - 1)
                if s == 0.0:
                    same.add(i - 1)
                pairs.append(k - 1)
                i, k = i - 1, k - 1
            elif abs(cost[i][k] - (cost[i - 1][k] + 1.0)) < 1e-9:
                i -= 1
            else:
                k -= 1
        if not pairs:
            continue
        a, b = hrd[min(pairs)][1], hrd[max(pairs)][1]
        if any(not (b < f["a"] or a > f["b"]) for f in found):
            continue  # the same stretch, seen from a worse end point
        share = sum(1 for c in counted if c in ok) / len(counted)
        if share < partial:
            continue
        paired = set(pairs)
        extra = sum(1 for x in range(min(pairs), max(pairs) + 1) if x not in paired and hrd[x][0] not in FILLERS)
        complete = share >= COMPLETE and counted[0] in ok and counted[-1] in ok and extra <= max(2, 0.15 * n)
        found.append({"a": a, "b": b, "s": heard[a]["s"], "e": heard[b]["e"], "share": round(share, 3), "extra": extra,
                      "complete": complete, "exact": complete and extra == 0 and all(c in ok for c in counted),
                      "first_heard": 0 in same, "last_heard": n - 1 in same,  # heard exactly as written
                      "said": " ".join(w["w"] for w in heard[a:b + 1])})
    return sorted(found, key=lambda f: f["a"])


def choose(takes: list[dict]) -> tuple[dict | None, str]:
    """The take to keep and its verdict: the last complete one ('ok' when it is exact, else 'check': a word was
    heard differently from the script, which may be the recogniser's doing); failing that the fullest partial
    one, the later of equals ('misread': words are missing, changed or repeated); or none ('missing')."""
    done = [t for t in takes if t["complete"]]
    if done:
        best = max(done, key=lambda t: (t.get("file", 0), t["a"]))
        return best, "ok" if best["exact"] else "check"
    if takes:
        return max(takes, key=lambda t: (t["share"], -t["extra"], t.get("file", 0), t["a"])), "misread"
    return None, "missing"


def assign(takes_by_line: dict[str, list[dict]]) -> dict[str, tuple[dict | None, str]]:
    """`choose` for every line, such that no stretch of the recording is used for two lines: when two lines want
    overlapping words (lines that share a phrase), the line that fits the stretch better keeps it and the other
    chooses again from its remaining takes. Takes carry `file` (order of the recording) besides `a` and `b`."""
    left = {k: list(v) for k, v in takes_by_line.items()}
    out = {k: choose(v) for k, v in left.items()}
    for _ in range(4 * len(out) + 4):
        clash = None
        ids = [k for k, (t, _) in out.items() if t]
        for x, p in enumerate(ids):
            for q in ids[x + 1:]:
                tp, tq = out[p][0], out[q][0]
                if tp.get("file") == tq.get("file") and not (tp["b"] < tq["a"] or tp["a"] > tq["b"]):
                    clash = (p, q)
                    break
            if clash:
                break
        if not clash:
            break
        p, q = clash
        # the take that covers more words is the better account of the stretch; then the fuller, the cleaner one
        fit = lambda k: (out[k][0]["b"] - out[k][0]["a"], out[k][0]["share"], -out[k][0]["extra"], -len(left[k]))
        loser = p if fit(p) < fit(q) else q
        left[loser] = [t for t in left[loser] if t is not out[loser][0]]
        out[loser] = choose(left[loser])
    return out


def rescue(order: list[str], chosen: dict[str, tuple[dict | None, str]], texts: dict[str, str], heard_by: dict[int, list[dict]],
           soft: frozenset[str] = frozenset(), least: float = 0.3) -> dict[str, dict]:
    """Lines that were not found by their words but can be placed by their neighbours: when the line before and
    the line after were both found (in the same file) and words that belong to no line were said between them,
    those words are searched for the line with a much lower bar (`least`: a third of its words). Such a take is
    'misread' by definition and is reported as placed by position. Only a single missing line between two found
    ones is placed this way; anything less certain stays missing. Returns {line id: take}."""
    out: dict[str, dict] = {}
    for x, lid in enumerate(order):
        if chosen[lid][0] is not None:
            continue
        before = chosen[order[x - 1]][0] if x > 0 else None
        after = chosen[order[x + 1]][0] if x + 1 < len(order) else None
        if (x > 0 and before is None) or (x + 1 < len(order) and after is None) or (before is None and after is None):
            continue
        k = (before or after)["file"]
        if before and after and (after["file"] != k or after["a"] <= before["b"]):
            continue
        heard = heard_by[k]
        lo, hi = (before["b"] + 1 if before else 0), (after["a"] if after else len(heard))
        used = {i for t, _ in chosen.values() if t and t["file"] == k for i in range(t["a"], t["b"] + 1)}
        free = [i for i in range(lo, hi) if i not in used]
        if not free:
            continue
        lo, hi = free[0], free[-1] + 1
        takes = find_takes(texts[lid], heard[lo:hi], soft, partial=least)
        if takes:
            t = max(takes, key=lambda t: (t["share"], t["a"]))
            out[lid] = t | {"a": t["a"] + lo, "b": t["b"] + lo, "file": k, "complete": False, "exact": False, "by_position": True}
    return out


def follow(order: list[str], texts: dict[str, str], heard: list[dict], soft: frozenset[str] = frozenset(),
           skip: frozenset[int] = frozenset()) -> dict[str, dict]:
    """The takes of a reading that goes through the script once, in order: the whole script is aligned with
    everything heard (less the words in `skip`: earlier takes that were said again), so a word between two
    lines goes to the line it belongs to even where the recogniser misheard its neighbours. Each line's take
    runs from the first to the last heard word paired with one of its words; a mispaired word that hangs more
    than half a second off the rest is let go. Returns {line id: take} for the lines that have one."""
    exp = [(u, n) for n, lid in enumerate(order) for t in asr.tokens(texts[lid]) for u in t["units"]]
    hrd = [(u, k) for k, w in enumerate(heard) if k not in skip for u in asr.units(w["w"])]
    per: dict[int, list[tuple[int, int | None, str]]] = {}
    spare: list[int] = []
    for i, j, kind in asr.align([u for u, _ in exp], [u for u, _ in hrd]):
        if i is None:
            if hrd[j][0] not in FILLERS:
                spare.append(hrd[j][1])
        else:
            per.setdefault(exp[i][1], []).append((i, j, kind))
    out: dict[str, dict] = {}
    first_unit = {}
    for i, (_, n) in enumerate(exp):
        first_unit.setdefault(n, i)
    for n, lid in enumerate(order):
        got = per.get(n, [])
        words = sorted({hrd[j][1] for _, j, _ in got if j is not None})
        sure = {hrd[j][1] for _, j, kind in got if j is not None and kind != "other"}
        while len(words) > 1 and words[0] not in sure and heard[words[1]]["s"] - heard[words[0]]["e"] > 0.5:
            words.pop(0)
        while len(words) > 1 and words[-1] not in sure and heard[words[-1]]["s"] - heard[words[-2]]["e"] > 0.5:
            words.pop()
        if not words:
            continue
        a, b = words[0], words[-1]
        p0, units = first_unit[n], [u for u, m in exp if m == n]
        ok = {i - p0 for i, j, kind in got if kind in ("same", "close") and a <= hrd[j][1] <= b}
        same = {i - p0 for i, j, kind in got if kind == "same" and a <= hrd[j][1] <= b}
        counted = [k for k, u in enumerate(units) if u not in soft]
        if len(counted) < 3:
            counted = list(range(len(units)))
        share = sum(1 for c in counted if c in ok) / len(counted)
        extra = sum(1 for k in spare if a < k < b)
        complete = share >= COMPLETE and counted[0] in ok and counted[-1] in ok and extra <= max(2, 0.15 * len(units))
        out[lid] = {"a": a, "b": b, "s": heard[a]["s"], "e": heard[b]["e"], "share": round(share, 3), "extra": extra,
                    "complete": complete, "exact": complete and extra == 0 and all(c in ok for c in counted),
                    "first_heard": 0 in same, "last_heard": len(units) - 1 in same,
                    "said": " ".join(w["w"] for w in heard[a:b + 1])}
    return out


def widen(take: dict, heard: list[dict], taken: set[int], gap: float = 0.2) -> tuple[int, int]:
    """The heard words to cut for a take. When the sentence's first (or last) word was not heard exactly as
    written, up to two words spoken right before (after) the take without a pause, and not part of another
    line's take, belong to it: a name the recogniser split in two ("Mol", "Bhav")."""
    a, b = take["a"], take["b"]
    for _ in range(2):
        if not take["first_heard"] and a > 0 and a - 1 not in taken and heard[a]["s"] - heard[a - 1]["e"] < gap:
            a -= 1
    for _ in range(2):
        if not take["last_heard"] and b + 1 < len(heard) and b + 1 not in taken and heard[b + 1]["s"] - heard[b]["e"] < gap:
            b += 1
    return a, b


def pause_cuts(pauses: list[list[float]], max_s: float = MAX_PAUSE, keep_s: float = KEEP_PAUSE) -> list[list[float]]:
    """The stretches to remove so that no pause is longer than `max_s`: the middle of each longer one, leaving
    `keep_s` of it."""
    return [[round(a + keep_s / 2, 3), round(b - keep_s / 2, 3)] for a, b in pauses if b - a > max_s + 1e-6]


def retime(t: float, cuts: list[list[float]]) -> float:
    """A time in the uncut clip, moved to where it is after `cuts` were removed."""
    return round(t - sum(min(t, b) - a for a, b in cuts if t > a), 3)


def level_gains(rms: dict[str, float], limit_db: float = LEVEL_DB) -> dict[str, float]:
    """The gain (a factor) that brings each clip's speech level to the middle one of all clips, by at most
    `limit_db` either way: lines recorded nearer to or farther from the microphone end up alike."""
    vals = sorted(v for v in rms.values() if v > 0)
    if not vals:
        return dict.fromkeys(rms, 1.0)
    mid, cap = vals[len(vals) // 2], 10 ** (limit_db / 20)
    return {k: (min(max(mid / v, 1 / cap), cap) if v > 0 else 1.0) for k, v in rms.items()}


# ---------------------------------------------------------------- audio

def _ff(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["ffmpeg", "-hide_banner", "-nostats", *args], capture_output=True, text=True, check=True)


def loudness(path: Path) -> float:
    err = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-af", "ebur128", "-f", "null", "-"],
                         capture_output=True, text=True, check=False).stderr
    m = re.search(r"I:\s+(-?[\d.]+) LUFS", err[err.rfind("Summary:"):])
    return float(m.group(1)) if m else -70.0


def _frames_db(x):
    """Level of every 10 ms, in dB."""
    import numpy as np

    hop = SR // 100
    n = len(x) // hop
    return 10 * np.log10((x[:n * hop].reshape(n, hop).astype(np.float64) ** 2).mean(axis=1) + 1e-12)


def quietest(x, seconds: float = NOISE_S) -> tuple[float, float] | None:
    """Where the recording is quietest for `seconds` on end, which is the room alone: (start in s, level in dB).
    Digital silence (a muted start) is not the room and is skipped."""
    import numpy as np

    db, k = _frames_db(x), round(seconds * 100)
    if len(db) <= k:
        return None
    total = np.cumsum(np.insert(db, 0, 0.0))
    mean = (total[k:] - total[:-k]) / k
    live = np.convolve(db > -90, np.ones(k), "valid") >= k - 0.5
    if not live.any():
        return None
    i = int(np.argmin(np.where(live, mean, np.inf)))
    return i / 100, round(float(mean[i]), 1)


def clean(src: Path, dst: Path) -> dict:
    """One recording, cleaned and brought to the common loudness: 48 kHz mono WAV."""
    import numpy as np

    tmp, den = dst.with_suffix(".pre.wav"), dst.with_suffix(".den.wav")
    _ff("-y", "-i", str(src), "-vn", "-ac", "1", "-ar", str(SR), "-af", HIGHPASS, "-c:a", "pcm_s16le", str(tmp))
    room = quietest(_read(tmp))
    if room:
        t0, d = room[0], NOISE_S
        _ff("-y", "-i", str(tmp), "-filter_complex",
            f"[0:a]asplit[a][b];[b]atrim={t0:.2f}:{t0 + d:.2f},asetpts=PTS-STARTPTS[n];[n][a]concat=n=2:v=0:a=1,"
            f"asendcmd=c='0.02 afftdn@dn sn start; {d - 0.02:.2f} afftdn@dn sn stop',afftdn@dn=nr={NR_DB},"
            f"atrim=start={d},asetpts=PTS-STARTPTS[o]", "-map", "[o]", "-ar", str(SR), "-c:a", "pcm_s16le", str(den))
    else:  # too short to have a quiet stretch: no noise reduction
        tmp.replace(den)
    tmp.unlink(missing_ok=True)
    was = loudness(den)
    gain = max(-20.0, min(FILE_LUFS - was, 30.0))
    # the room's level after noise reduction, at the level the file is brought to: the gate opens a little above it
    floor = float(np.percentile(_frames_db(_read(den)), 10)) + gain
    gate = 10 ** (max(-54.0, min(floor + GATE_OVER_DB, -30.0)) / 20)
    _ff("-y", "-i", str(den), "-af", f"volume={gain:.2f}dB,{POST.format(gate=gate, range=GATE_RANGE)}", "-ar", str(SR),
        "-c:a", "pcm_s16le", str(dst))
    den.unlink()
    return {"lufs_in": was, "gain_db": round(gain, 2), "room_db": room[1] if room else None,
            "noise_from_s": room[0] if room else None, "gate_db": round(20 * np.log10(gate), 1)}


def _read(path: Path):
    import numpy as np

    with wave.open(str(path)) as w:
        return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768


def _write(path: Path, y) -> None:
    import numpy as np

    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(y, -1, 1) * 32767).astype(np.int16).tobytes())


def _env(x, hop: int):
    import numpy as np

    n = len(x) // hop
    return np.sqrt((x[:n * hop].astype(np.float64).reshape(n, hop) ** 2).mean(axis=1)) if n else np.zeros(0)


def edges(loud, heard: list[dict], a: int, b: int, lead: float = 0.06, tail: float = 0.14, min_gap: float = 0.15) -> tuple[float, float]:
    """Where to cut for heard words a..b, in seconds. `loud` says, per 10 ms, whether there is sound.

    A recogniser's word times are loose around a silence: the word after it is often given the silence too, and
    the word before it may be ended early or late. So the cut is put at the silence itself. Start: the last
    silence of at least `min_gap` between the start of the previous word and the body of the first word; the
    clip starts `lead` before that silence ends. End: the first such silence after the last word has begun; the
    clip ends `tail` into it. Where the speech runs on without a silence, the cut is halfway between the two
    words, as close to the wanted word as the handle allows."""
    n = len(loud)

    def silences(t_from: float, t_to: float) -> list[tuple[int, int]]:
        """Silent runs (first frame, frame after the last) that begin in the window; a run is followed to its end."""
        out, i, stop = [], max(0, int(t_from * 100)), min(n, int(t_to * 100))
        while i < stop:
            if loud[i]:
                i += 1
                continue
            k = i
            while k < n and not loud[k]:
                k += 1
            if k - i >= round(min_gap * 100):
                out.append((i, k))
            i = k
        return out

    first, last = heard[a], heard[b]
    before = heard[a - 1] if a > 0 else None
    after = heard[b + 1] if b + 1 < len(heard) else None
    gaps = silences(before["s"] if before else max(0.0, first["s"] - 1.5), first["e"] - min(0.15, 0.5 * (first["e"] - first["s"])))
    if gaps:
        g0, g1 = gaps[-1]
        t0 = max(g1 / 100 - lead, g0 / 100)
    else:
        t0 = max((before["e"] + first["s"]) / 2, first["s"] - lead) if before else max(0.0, first["s"] - lead)
    gaps = silences(last["s"] + min(0.15, 0.5 * (last["e"] - last["s"])), after["e"] if after else min(n / 100, last["e"] + 1.5))
    gaps = [g for g in gaps if g[0] / 100 > t0]
    if gaps:
        g0, g1 = gaps[0]
        t1 = min(g0 / 100 + tail, g1 / 100)
    else:
        t1 = min((last["e"] + after["s"]) / 2, last["e"] + tail) if after else min(n / 100, last["e"] + tail)
    return round(t0, 3), round(max(t1, t0 + 0.05), 3)


def cut(x, loud, heard: list[dict], a: int, b: int, shorten: bool = True):
    """Cut heard words a..b out of the cleaned recording `x` (float samples at 48 kHz; `loud`: per 10 ms, whether
    there is sound): from the silence before the first word to the silence after the last (`edges`), long
    pauses inside shortened (unless `shorten` is off: a take that is kept whole), ends faded. Returns the
    samples and the clip's facts (length, pauses, word times, speech level)."""
    import numpy as np

    hop = SR // 100
    t0, t1 = edges(loud, heard, a, b)
    y = x[int(t0 * SR):int(t1 * SR)].copy()
    ly = loud[round(t0 * 100):round(t0 * 100) + len(y) // hop]
    idx = np.flatnonzero(ly)
    pauses, run = [], None
    for i in range(int(idx[0]) if idx.size else 0, int(idx[-1]) + 1 if idx.size else 0):
        if not ly[i]:
            run = i if run is None else run
        elif run is not None:
            if i - run >= 9:
                pauses.append([run / 100, i / 100])
            run = None
    cuts = pause_cuts(pauses) if shorten else []
    fade = int(0.012 * SR)
    ramp = np.linspace(0.0, 1.0, fade, dtype=np.float32)
    for c0, c1 in reversed(cuts):  # remove the middle of each long pause, with a short cross-fade
        p, q = int(c0 * SR), int(c1 * SR)
        y[p - fade:p] = y[p - fade:p] * (1 - ramp) + y[q - fade:q] * ramp
        y = np.concatenate([y[:p], y[q:]])
    y[:fade] *= ramp
    y[-fade:] *= ramp[::-1]
    env = _env(x[int(t0 * SR):int(t1 * SR)], hop)
    speech = env[ly[:len(env)]] if len(env) else env
    words = [{"w": h["w"], "s": retime(min(max(h["s"] - t0, 0.0), t1 - t0), cuts), "e": retime(min(max(h["e"] - t0, 0.0), t1 - t0), cuts)}
             for h in heard[a:b + 1]]
    return y, {"dur": round(len(y) / SR, 3), "words": words, "cut_from": t0, "cut_to": t1,
               "pauses": [[retime(p, cuts), retime(q, cuts)] for p, q in pauses], "pauses_shortened": len(cuts),
               "rms": float(np.sqrt((speech ** 2).mean())) if speech.size else 0.0}


def sound(x):
    """Per 10 ms of the cleaned recording, whether there is sound: above 3 % of the speech level (its 98th
    percentile) and above three times the room's own level (its 10th), so a noisy room is not all 'sound'."""
    import numpy as np

    env = _env(x, SR // 100)
    if not env.size:
        return env > 1
    return env > max(0.004, 0.03 * float(np.percentile(env, 98)), 3.0 * float(np.percentile(env, 10)))


# ---------------------------------------------------------------- the engine

def sources(folder: Path) -> list[Path]:
    """The recordings, oldest first (a later file's take of a line replaces an earlier one's)."""
    files = [p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in EXTS] if folder.is_dir() else []
    return sorted(files, key=lambda p: (p.stat().st_mtime, p.name))


def said(it: dict) -> str:
    """The sentence to look for: as the reader said it where that is known (`said`), else as scripted."""
    return it.get("said") or it["text"]


def synth(items: list[dict], out_dir: Path, voice: dict) -> dict[str, dict]:
    """One clip per item ([{"id", "text": the line as written}]) cut from the recordings in
    `voice["dir"]` (demo/out/voice). Writes a report beside them (report.md, report.json). Stops with the list of
    lines to redo if any line was never said."""
    import numpy as np

    folder = ROOT / voice.get("dir", "demo/out/voice")
    files = sources(folder)
    if not files:
        raise SystemExit(f"no recordings in {folder}: put the audio there as all.m4a (any common format; or one file per scene: "
                         f"intro.m4a, sie.m4a, ...). The lines to read are in demo/out/recording-script.md "
                         f"(uv run python demo/narrate.py --script).")
    out_dir.mkdir(parents=True, exist_ok=True)
    work = folder / "work"
    work.mkdir(exist_ok=True)
    cleaned, levels = [], {}
    for f in files:
        dst = work / f"{f.stem}{f.suffix.replace('.', '-')}.wav"
        meta = dst.with_suffix(".json")
        if not dst.exists() or not meta.exists() or dst.stat().st_mtime < f.stat().st_mtime:
            print(f"cleaning {f.name}", flush=True)
            meta.write_text(json.dumps(clean(f, dst)))
        levels[f.name] = json.loads(meta.read_text())
        cleaned.append(dst)
    heard_by = asr.words(cleaned, prompt=voice.get("asr_prompt", ""), model=voice.get("asr_model", "medium.en"), cache_dir=work)
    soft = frozenset(u for name in voice.get("asr_names", []) for u in asr.units(name))
    # every take of every line in every file; a later file counts as later. A line is looked for as it is
    # written (the caption a reader sees): numbers and initialisms are compared by sound anyway.
    takes_by = {it["id"]: [t | {"file": k} for k, c in enumerate(cleaned)
                           for t in find_takes(said(it), heard_by[str(c)], soft)] for it in items}
    chosen = assign(takes_by)
    order = [it["id"] for it in items]
    for lid, take in rescue(order, chosen, {it["id"]: said(it) for it in items},
                            {k: heard_by[str(c)] for k, c in enumerate(cleaned)}, soft).items():
        chosen[lid] = (take, "misread")
    # One continuous take (every line there, once, in the script's order, in one file) is kept as it is:
    # nothing inside it is cut, moved or levelled line by line, and the timeline follows the reading
    # (narrate.py). Otherwise the lines are cut out and put in order with the storyboard's gaps.
    keep = voice.get("keep_take", "auto")

    def one_pass() -> bool:
        found = [chosen[i][0] for i in order]
        return all(found) and len({t["file"] for t in found}) == 1 and all(x["b"] < y["a"] for x, y in itertools.pairwise(found))

    in_order = one_pass()
    if in_order:  # the line ends are then settled over the whole reading at once, not line by line
        k = chosen[order[0]][0]["file"]
        used = {i for t, _ in chosen.values() for i in range(t["a"], t["b"] + 1)}
        # an earlier complete take of a line, said again later: its words are left out of the alignment
        again = frozenset(i for lid, ts in takes_by.items() for t in ts
                          if t["file"] == k and t["complete"] and t["b"] < chosen[lid][0]["a"]
                          and not used & set(range(t["a"], t["b"] + 1)) for i in range(t["a"], t["b"] + 1))
        for lid, t in follow(order, {it["id"]: said(it) for it in items}, heard_by[str(cleaned[k])], soft, again).items():
            chosen[lid] = (t | {"file": k}, "ok" if t["exact"] else "check" if t["complete"] else "misread")
        in_order = one_pass()
    if keep is True and not in_order:
        raise SystemExit("voice.keep_take is set, but the lines are not all in the recording once and in the script's order; "
                         f"see {folder / 'report.md'} after setting it to \"auto\"")
    whole = bool(in_order and keep in (True, "auto"))
    taken: dict[int, set[int]] = {}
    for take, _ in chosen.values():
        if take:
            taken.setdefault(take["file"], set()).update(range(take["a"], take["b"] + 1))
    audio, floors, cut_y, out, rows = {}, {}, {}, {}, []
    for n, it in enumerate(items, 1):
        take, verdict = chosen[it["id"]]
        if not take:
            rows.append({"line": n, "id": it["id"], "verdict": "missing", "text": said(it), "heard": "", "takes": 0})
            continue
        k = take["file"]
        heard = heard_by[str(cleaned[k])]
        if k not in audio:
            audio[k] = _read(cleaned[k])
            floors[k] = sound(audio[k])
        a, b = widen(take, heard, taken[k] - set(range(take["a"], take["b"] + 1)))
        cut_y[it["id"]], clip = cut(audio[k], floors[k], heard, a, b, shorten=not whole)
        out[it["id"]] = clip | {"path": str(out_dir / f"{it['id']}.wav"), "src": str(cleaned[k]), "take": whole}
        prev = next((chosen[i][0] for i in reversed(order[:n - 1]) if chosen[i][0]), None)
        note = ("placed by its position between the lines around it; " if take.get("by_position") else "") + (
            "said before the line that precedes it in the script; " if prev and prev["file"] == k and prev["a"] > take["a"] else "")
        rows.append({"line": n, "id": it["id"], "verdict": verdict, "text": said(it), "heard": " ".join(h["w"] for h in heard[a:b + 1]),
                     "file": files[k].name, "at": [clip["cut_from"], clip["cut_to"]], "share": take["share"], "extra": take["extra"],
                     "takes": len(takes_by[it["id"]]), "pauses_shortened": clip["pauses_shortened"], "dur": clip["dur"],
                     "note": note.rstrip("; ")})
    gains = dict.fromkeys(out, 1.0) if whole else level_gains({k: c["rms"] for k, c in out.items()})
    for k, y in cut_y.items():
        _write(Path(out[k]["path"]), y * gains[k])
        out[k]["gain_db"] = round(20 * float(np.log10(gains[k])), 2)
    for r in rows:
        if r["id"] in out:
            r["level_db"] = out[r["id"]]["gain_db"]
    report(rows, files, levels, folder, whole)
    gone = [r for r in rows if r["verdict"] == "missing"]
    if gone:
        raise SystemExit("these lines were not found in the recording; say them again (any new file in the same folder) and run again:\n  "
                         + "\n  ".join(f"line {r['line']} [{r['id']}]: {r['text']}" for r in gone)
                         + f"\nsee {folder / 'report.md'}")
    return out


def report(rows: list[dict], files: list[Path], levels: dict, folder: Path, whole: bool = False) -> None:
    (folder / "report.json").write_text(json.dumps({"files": levels, "kept_as_one_take": whole, "lines": rows}, ensure_ascii=False, indent=1))
    bad = [r for r in rows if r["verdict"] != "ok"]
    L = ["# Recording report", "",
         f"{len(files)} file(s): " + ", ".join(f"{f.name} ({levels[f.name]['lufs_in']} LUFS as recorded, {levels[f.name]['gain_db']:+} dB)" for f in files)
         + f". {sum(r['verdict'] == 'ok' for r in rows)} of {len(rows)} lines found complete; "
         f"{sum(r['verdict'] == 'check' for r in rows)} complete with a word heard differently; "
         f"{sum(r['verdict'] == 'misread' for r in rows)} with words missing, changed or repeated; "
         f"{sum(r['verdict'] == 'missing' for r in rows)} not found. {sum(max(r['takes'] - 1, 0) for r in rows)} earlier takes left out; "
         f"{sum(r.get('pauses_shortened', 0) for r in rows)} long pauses shortened. "
         + ("Every line is there once and in order, so the recording is kept as one take: nothing inside it is cut or moved, and "
            "the video's timeline follows the reading." if whole else
            "The lines are cut out one by one and put in the script's order with the storyboard's gaps."), ""]
    if bad:
        L += ["## Lines to check or redo", "", ("*check*: the line is complete, but a word was heard differently from the script. "
              "Compare what was heard: a name the recogniser spelt its own way is not a mistake and needs nothing. *misread*: words "
              "are missing, changed or said twice; the line is in the video as it was said. *missing*: never said; the build stops. "
              "To redo a line, say just that line again, whole, into any new file in the same folder, and run the build again."), ""]
        L += [f"- line {r['line']} `{r['id']}` ({r['verdict']}{', ' + r['note'] if r.get('note') else ''}): {r['text']}"
              + (f"\n  - heard: {r['heard']}" if r["heard"] else "") for r in bad]
        L.append("")
    L += ["## All lines", "", "| line | beat | verdict | takes | file | from s | to s | words heard | level dB | heard |", "|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        at = r.get("at") or ["", ""]
        L.append(f"| {r['line']} | {r['id']} | {r['verdict']} | {r['takes']} | {r.get('file', '')} | {at[0]} | {at[1]} | "
                 f"{'' if 'share' not in r else format(r['share'], '.0%')} | {r.get('level_db', '')} | {r['heard'].replace('|', '/')} |")
    (folder / "report.md").write_text("\n".join(L) + "\n")
    print(f"recording: {len(rows) - len(bad)} of {len(rows)} lines complete" + (f"; to check or redo: {', '.join(str(r['line']) for r in bad)}" if bad else "")
          + f" (report: {folder / 'report.md'})", flush=True)
