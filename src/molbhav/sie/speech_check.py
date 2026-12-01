"""Whisper on real Hindi/Marathi speech (Google FLEURS test split, CC-BY-4.0, read speech).
Word error rate and number error rate are reported separately. Clips with digits or number
words in the reference are preferred, since numbers are what matters for quotes.
Run: uv run python -m molbhav.sie.speech_check [clips_per_lang]
Writes bench/results/sie-speech-<date>/speech.json. FLEURS data stays in bench/cache/fleurs.
"""

from __future__ import annotations

import csv
import json
import re
import sys
import tarfile
import time
from datetime import date
from pathlib import Path

from molbhav.intake.numbers import parse_numbers
from molbhav.sie import Sie

CACHE = Path("bench/cache/fleurs")
OUT = Path(f"bench/results/sie-speech-{date.today().isoformat()}")


def norm(t: str) -> list[str]:
    return re.sub(r"[^\wऀ-ॿ\s]", " ", t.lower()).split()


def edit_distance(a: list[str], b: list[str]) -> int:
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return prev[-1]


def numbers(t: str) -> list[float]:
    return sorted(n.value for n in parse_numbers(t))


def prepare(n: int) -> None:
    """Extract the n clips per language the check will use (numbers first) and write
    bench/cache/fleurs/clips/<lang>/manifest.json, so the big tar.gz files can be deleted."""
    for lang in ("hi_in", "mr_in"):
        rows = list(csv.reader((CACHE / f"{lang}.tsv").open(encoding="utf-8"), delimiter="\t"))
        by_file = {r[1]: r[2] for r in rows if len(r) > 3}
        withnum = [f for f, t in by_file.items() if parse_numbers(t)]
        pick = (withnum + [f for f in by_file if f not in set(withnum)])[:n]
        dest = CACHE / "clips" / lang
        dest.mkdir(parents=True, exist_ok=True)
        with tarfile.open(CACHE / f"{lang}.tar.gz") as tf:
            members = {Path(m.name).name: m for m in tf.getmembers() if m.isfile()}
            kept = {}
            for f in pick:
                if f in members:
                    (dest / f).write_bytes(tf.extractfile(members[f]).read())
                    kept[f] = by_file[f]
        (dest / "manifest.json").write_text(json.dumps(kept, ensure_ascii=False, indent=1))
        print(lang, len(kept), "clips ->", dest)


def run(n: int) -> None:
    s = Sie(timeout_s=1800)
    OUT.mkdir(parents=True, exist_ok=True)
    result: dict = {}
    for lang in ("hi_in", "mr_in"):
        dest = CACHE / "clips" / lang
        by_file = json.loads((dest / "manifest.json").read_text())
        pick = list(by_file)[:n]
        per = []
        for f in pick:
            audio = (dest / f).read_bytes()
            t = time.time()
            r = s.extract_item(
                "openai/whisper-large-v3-turbo",
                {"audio": {"data": audio, "format": "wav"}},
                options={"timestamp_granularities": ["segment"]},
                tag="audio",
            )
            hyp = (r.get("data") or {}).get("text", "").strip()
            ref = by_file[f]
            per.append(
                {
                    "file": f,
                    "ref": ref,
                    "hyp": hyp,
                    "s": round(time.time() - t, 1),
                    "ref_numbers": numbers(ref),
                    "hyp_numbers": numbers(hyp),
                    "word_errors": edit_distance(norm(ref), norm(hyp)),
                    "ref_words": len(norm(ref)),
                }
            )
            (OUT / "speech.json").write_text(
                json.dumps({**result, lang: {"clips": per}}, ensure_ascii=False, indent=1)
            )
            print(lang, len(per), flush=True)
        words = sum(p["ref_words"] for p in per)
        nclips = [p for p in per if p["ref_numbers"]]
        result[lang] = {
            "clips": per,
            "n_clips": len(per),
            "wer": round(sum(p["word_errors"] for p in per) / max(words, 1), 4),
            "n_clips_with_numbers": len(nclips),
            "number_exact_clip_rate": round(
                sum(p["ref_numbers"] == p["hyp_numbers"] for p in nclips) / max(len(nclips), 1), 4
            ),
            "mean_latency_s": round(sum(p["s"] for p in per) / max(len(per), 1), 1),
        }
        (OUT / "speech.json").write_text(json.dumps(result, ensure_ascii=False, indent=1))
    print({k: {m: v[m] for m in v if m != "clips"} for k, v in result.items()})


if __name__ == "__main__":
    if sys.argv[1:2] == ["prepare"]:
        prepare(int(sys.argv[2]) if len(sys.argv) > 2 else 15)
    else:
        run(int(sys.argv[1]) if len(sys.argv) > 1 else 15)
