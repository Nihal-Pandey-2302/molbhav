"""Score language detection on world's labelled inputs, using the read cache for voice, photo and
PDF text (fill it first with molbhav.intake.fill_cache). Writes bench/results/lang-<date>.json.
Run: uv run python -m molbhav.intake.lang_eval
"""

from __future__ import annotations

import json
from collections import Counter
from datetime import date
from pathlib import Path

from molbhav.intake.lang import detect
from molbhav.intake.read import _cache_get, cache_key

D = Path("world/scenarios/s00-labelled")


def main() -> None:
    conf: Counter = Counter()
    misses = []
    for lab in json.loads((D / "labels.json").read_text()):
        f = D / "inputs" / lab["file"]
        if lab["kind"] == "text":
            text = f.read_text()
        else:
            rec = _cache_get(cache_key(f, lab["kind"]))
            if not rec:
                continue
            text = rec["text"]
        pred = detect(text)
        conf[f"{lab['kind']}|{lab['lang']}|{pred}"] += 1
        if pred != lab["lang"]:
            misses.append(
                {"msg_id": lab["msg_id"], "gold": lab["lang"], "pred": pred, "text": text[:100]}
            )
    n = sum(conf.values())
    ok = sum(v for k, v in conf.items() if k.split("|")[1] == k.split("|")[2])
    out = {"n": n, "correct": ok, "confusion": dict(conf), "misses": misses,
           "note": "word lists were tuned on these same dev files; hint not used"}  # fmt: skip
    p = Path(f"bench/results/lang-{date.today().isoformat()}.json")
    p.write_text(json.dumps(out, ensure_ascii=False, indent=1))
    print(f"{ok}/{n} -> {p}")


if __name__ == "__main__":
    main()
