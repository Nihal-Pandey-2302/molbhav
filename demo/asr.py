#!/usr/bin/env python3
"""Where each word is spoken: speech recognition with word times, and alignment of what was heard to a script.

Two uses in the video build:

- `narrate.py` listens to every clip of the voice and aligns the words to the sentence, so a shot that belongs
  to a word ("... as Hinglish texts, Marathi voice notes ...") starts when that word is spoken, and a caption
  that is split in two changes where the voice gets there;
- `verify.py` listens to the finished video's sound track and checks, cue by cue, that the caption on screen
  is what is being said, and when.

Recognition is faster-whisper on the CPU, run in an isolated uv environment (the project's dependencies do not
change). The model is downloaded to ~/.cache/molbhav/asr/ and removed by `demo/build.py` when the build is done.
Word lists for clips are cached beside the clips (they depend on the audio only, never on the timeline).
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import tempfile
from difflib import SequenceMatcher
from pathlib import Path

CACHE = Path.home() / ".cache" / "molbhav" / "asr"
MODEL = "small.en"
WITH = ["faster-whisper==1.1.1", "requests"]  # faster-whisper imports requests without declaring it
THREADS = 4

_ONES = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"]
_TENS = ["twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]


# ---------------------------------------------------------------- recognition (in its own environment)

def _run(job: dict) -> None:
    import numpy as np
    from faster_whisper import WhisperModel

    model = WhisperModel(job["model"], device="cpu", compute_type="int8", cpu_threads=job["threads"],
                         download_root=job["root"])
    out = {}
    for path in job["files"]:
        # decoded by ffmpeg (any format a phone records), not by the library's own reader
        pcm = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-vn", "-ac", "1", "-ar", "16000", "-f", "f32le", "-"],
                             capture_output=True, check=True).stdout
        segs, _ = model.transcribe(np.frombuffer(pcm, dtype=np.float32), language="en", beam_size=5, word_timestamps=True,
                                   condition_on_previous_text=False, vad_filter=False,
                                   initial_prompt=job.get("prompt") or None)
        out[path] = [{"w": w.word.strip(), "s": round(w.start, 3), "e": round(w.end, 3)} for s in segs for w in s.words]
        print(f"  heard {Path(path).name}: {len(out[path])} words", flush=True)
    Path(job["out"]).write_text(json.dumps(out, ensure_ascii=False))


def words(files: list[Path], *, prompt: str = "", model: str = MODEL, cache_dir: Path | None = None) -> dict[str, list[dict]]:
    """`{path: [{"w": word, "s": start, "e": end}, ...]}` for each audio file. With `cache_dir`, results are
    kept there under the hash of the audio bytes."""
    out: dict[str, list[dict]] = {}
    todo: list[Path] = []
    keys: dict[str, Path] = {}
    for f in files:
        if cache_dir is not None:
            key = hashlib.sha1(f.read_bytes() + f"|{model}|{prompt}".encode()).hexdigest()
            keys[str(f)] = cache_dir / f"{key}.words.json"
            if keys[str(f)].is_file():
                out[str(f)] = json.loads(keys[str(f)].read_text())
                continue
        todo.append(f)
    if todo:
        CACHE.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="asr-", dir=CACHE) as tmp:
            job = Path(tmp) / "job.json"
            res = Path(tmp) / "out.json"
            job.write_text(json.dumps({"model": model, "threads": THREADS, "root": str(CACHE / "models"), "prompt": prompt,
                                       "files": [str(f) for f in todo], "out": str(res)}))
            cmd = ["uv", "run", "--isolated", "--no-project", "--python", "3.12"]
            for d in WITH:
                cmd += ["--with", d]
            print(f"listening to {len(todo)} audio file(s) with faster-whisper {model} ({len(files) - len(todo)} cached)", flush=True)
            subprocess.run(["nice", "-n", "10", *cmd, "python", "-I", str(Path(__file__).resolve()), "--run", str(job)], check=True)
            got = json.loads(res.read_text())
        for f in todo:
            out[str(f)] = got[str(f)]
            if cache_dir is not None:
                cache_dir.mkdir(parents=True, exist_ok=True)
                keys[str(f)].write_text(json.dumps(got[str(f)], ensure_ascii=False))
    return out


# ---------------------------------------------------------------- alignment (plain Python, tested)

def _int_words(n: int) -> list[str]:
    if n < 20:
        return [_ONES[n]]
    if n < 100:
        return [_TENS[n // 10 - 2]] + ([] if n % 10 == 0 else [_ONES[n % 10]])
    if n < 1000:
        return [_ONES[n // 100], "hundred"] + ([] if n % 100 == 0 else _int_words(n % 100))
    for size, name in ((10 ** 9, "billion"), (10 ** 6, "million"), (1000, "thousand")):
        if n >= size:
            return _int_words(n // size) + [name] + ([] if n % size == 0 else _int_words(n % size))
    return [str(n)]


def _number(tok: str) -> list[str]:
    whole, _, frac = tok.replace(",", "").partition(".")
    out = _int_words(int(whole)) if whole else []
    if frac:
        out += ["point"] + [_ONES[int(c)] for c in frac]
    return out


_PIECE = re.compile(r"\d[\d,]*(?:\.\d+)?|[A-Za-z]+(?:['’][A-Za-z]+)?")


def units(word: str) -> list[str]:
    """A written word as the sounds to compare: numbers as their words ('55,400' -> fifty five thousand four
    hundred), '%' as percent, initialisms as letters ('SIE', 'S-I-E' -> s i e), the rest lower-cased."""
    out: list[str] = []
    word = word.replace("%", " percent ")
    for piece in _PIECE.findall(word):
        if piece[0].isdigit():
            out += _number(piece.rstrip(",."))
            continue
        for part in re.findall(r"[A-Z]+(?![a-z])|[A-Z]?[a-z'’]+", piece) or [piece]:  # PaddleOCR -> Paddle, OCR
            if part.isupper() and 2 <= len(part) <= 5:
                out += list(part.lower())
            else:
                out.append(part.lower().replace("'", "").replace("’", ""))
    return out


def tokens(text: str) -> list[dict]:
    """The words of a script with their place in it: [{"i": character index, "text": word, "units": [...]}]."""
    return [{"i": m.start(), "text": m.group(0), "units": units(m.group(0))} for m in
            re.finditer(r"\d[\d,]*(?:\.\d+)?%?|[A-Za-z]+(?:['’][A-Za-z]+)?", text)]


def _close(a: str, b: str) -> bool:
    return len(a) > 2 and len(b) > 2 and SequenceMatcher(None, a, b).ratio() >= 0.72


def align(expected: list[str], heard: list[str]) -> list[tuple[int | None, int | None, str]]:
    """Global alignment of two unit sequences. Returns pairs (index in expected or None, index in heard or None,
    kind) where kind is 'same', 'close' (spelt differently, sounds alike), 'other', 'missing' or 'extra'."""
    n, m = len(expected), len(heard)
    cost = [[0.0] * (m + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        cost[i][0] = float(i)
    for j in range(1, m + 1):
        cost[0][j] = float(j)

    def sub(i: int, j: int) -> float:
        a, b = expected[i], heard[j]
        return 0.0 if a == b else 0.35 if _close(a, b) else 1.2

    for i in range(1, n + 1):
        for j in range(1, m + 1):
            cost[i][j] = min(cost[i - 1][j - 1] + sub(i - 1, j - 1), cost[i - 1][j] + 1.0, cost[i][j - 1] + 1.0)
    pairs: list[tuple[int | None, int | None, str]] = []
    i, j = n, m
    while i or j:
        if i and j and abs(cost[i][j] - (cost[i - 1][j - 1] + sub(i - 1, j - 1))) < 1e-9:
            s = sub(i - 1, j - 1)
            pairs.append((i - 1, j - 1, "same" if s == 0 else "close" if s < 1 else "other"))
            i, j = i - 1, j - 1
        elif i and abs(cost[i][j] - (cost[i - 1][j] + 1.0)) < 1e-9:
            pairs.append((i - 1, None, "missing"))
            i -= 1
        else:
            pairs.append((None, j - 1, "extra"))
            j -= 1
    return pairs[::-1]


def match(text: str, heard: list[dict]) -> list[dict]:
    """Each word of `text` with when it was heard: the script's tokens, each with `s`/`e` (seconds; None if the
    word was not recognised), `heard` (what was recognised in its place) and `kind` ('same', 'close', 'other',
    'missing': the worst of its units)."""
    toks = tokens(text)
    exp = [(u, k) for k, t in enumerate(toks) for u in t["units"]]
    hrd = [(u, k) for k, w in enumerate(heard) for u in units(w["w"])]
    rank = {"same": 0, "close": 1, "other": 2, "missing": 3}
    for t in toks:
        t.update(s=None, e=None, heard=[], kind="same", n=len(t["units"]), n_ok=0)
    for a, b, kind in align([u for u, _ in exp], [u for u, _ in hrd]):
        if a is None:
            continue
        t = toks[exp[a][1]]
        if rank[kind] > rank[t["kind"]]:
            t["kind"] = kind
        if b is not None:
            w = heard[hrd[b][1]]
            if kind in ("same", "close"):
                t["n_ok"] += 1
                t["s"] = w["s"] if t["s"] is None else min(t["s"], w["s"])
                t["e"] = w["e"] if t["e"] is None else max(t["e"], w["e"])
            if w["w"] not in t["heard"]:
                t["heard"].append(w["w"])
    return toks


def anchors(text: str, heard: list[dict]) -> list[list[float]]:
    """[[character index, seconds], ...] for the words of `text` that were recognised, in order, times rising."""
    out: list[list[float]] = []
    for t in match(text, heard):
        if t["s"] is not None and t["kind"] in ("same", "close") and (not out or t["s"] >= out[-1][1]):
            out.append([t["i"], t["s"]])
    return out


def main() -> int:
    if len(sys.argv) == 3 and sys.argv[1] == "--run":  # inside the recogniser's environment
        _run(json.loads(Path(sys.argv[2]).read_text()))
        return 0
    print(__doc__)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
