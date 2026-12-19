"""FS45: classify every wrong number on the dev voice inputs. Wrong numbers come from eval's cascade rows (`pred_today` against the
labels); the transcript is the stored read (read cache, never a new read). Classes:
  whisper     the label's value is in neither the transcript's digits nor its number words: the speech model heard something else
  parse       the label's value is written in the transcript but `parse_numbers` does not produce it (number-word or lakh/hazaar forms)
  extraction  `parse_numbers` produces the label's value, but the predicted line carries another one
`python -m molbhav.intake.voice_numbers` -> bench/results/voice-numbers-<date>/{results.json,SUMMARY.md}"""

from __future__ import annotations

import json
import os
import sys
from collections import Counter
from datetime import date
from pathlib import Path

NUM = ("qty", "rate", "freight_amount", "loading_amount", "advance_pct", "credit_days")
SRC = "bench/results/cascade-eval-final-2026-12-14/results.jsonl"


def transcript(item) -> str | None:
    os.environ.setdefault("MOLBHAV_READ_STRICT", "1")
    os.environ["MOLBHAV_READ_LEGACY"] = "on"
    from molbhav.eval.extraction import to_message
    from molbhav.intake.read import read

    try:
        return read(to_message(item), lang_hint=item.lang).text or ""
    except Exception:  # noqa: BLE001 - not in the cache
        return None


def classify(value: float, text: str, nums: list[float]) -> str:
    if any(abs(value - n) < 0.01 for n in nums):
        return "extraction"
    from molbhav.intake.digits import grounds

    ok, _ = grounds(value, text)
    return "parse" if ok else "whisper"


def main(argv: list[str]) -> None:
    from molbhav.eval.extraction import FIELDS, field_verdict, load_labels, pair_lines
    from molbhav.intake.numbers import parse_numbers

    labels = {i.input_id: i for i in load_labels()}
    rows = [json.loads(line) for line in open(SRC)]  # noqa: SIM115 CI lint: behaviour-neutral, 2026-12-19
    out, cls = [], Counter()
    for r in rows:
        it = labels.get(r["input_id"])
        if it is None or r["kind"] != "voice" or r.get("error"):
            continue
        text = transcript(it)
        if text is None:
            cls["no stored transcript"] += 1
            continue
        nums = [float(n.value) for n in parse_numbers(text)]
        for p, lab in pair_lines(r["pred_today"], it.lines):
            for f in NUM:
                lv = lab.get(f)
                if lv is None:
                    continue
                pv = p.get(f) if p else None
                if field_verdict(f, pv, lv) == "right":
                    continue
                c = classify(float(lv), text, nums)
                cls[c] += 1
                out.append({"input": r["input_id"], "field": f, "label": lv, "pred": pv, "class": c, "text": text[:240]})
    d = Path(f"bench/results/voice-numbers-{date.today().isoformat()}")
    d.mkdir(parents=True, exist_ok=True)
    (d / "results.json").write_text(json.dumps({"classes": dict(cls), "rows": out}, ensure_ascii=False, indent=1))
    print(dict(cls))
    for o in out[:60]:
        print(o["class"], o["input"][-26:], o["field"], "label", o["label"], "pred", o["pred"], "::", o["text"][:100].replace("\n", " "))
    del FIELDS


if __name__ == "__main__":
    main(sys.argv[1:])
