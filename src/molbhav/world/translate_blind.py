"""FW33: blind meaning grade of translation candidates (sie's blind-20.json). Haiku grades; no key is ever read.

    uv run python -m molbhav.world.translate_blind --in bench/results/translate-<date>/blind-20.json \\
        --out world/results/translate-blind-<date>

Input: a JSON list of {"id", "source", "translations": {"A": text|null, "B": ..., "C": ...}}; labels are shuffled, model
names are not in the file. Refuses any file called results.json (that is the key). Null translations are skipped.
Output: grades.json = [{"id", "grades": {label: {"meaning": 1-5, "item_error": bool, "terms_error": bool, "note": str}}}]
and SUMMARY.md (per-label mean meaning and error counts). The judge sees the source and the labelled candidates together
for one item, so it can compare, but never a model name.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

SYSTEM = (
    "You grade English translations of short supplier messages from Indian traders (Hindi, Marathi, or Hinglish in "
    "Devanagari), written for a purchasing agent. For each labelled candidate, judge only whether the meaning a buyer "
    "needs is kept. Give meaning 1-5 (5 = faithful, nothing a buyer would act on is lost or changed; 3 = understandable "
    "but something small is wrong; 1 = misleading). Mark item_error true when an item name, size, grade, brand or unit is "
    "wrong, and terms_error true when a price, quantity, GST (included or extra), freight, credit days, advance or date is "
    "wrong or flipped. A different tone or word order is not an error. Answer ONE JSON object only: "
    '{"grades":{"<label>":{"meaning":1-5,"item_error":true|false,"terms_error":true|false,"note":"<short, empty if none>"}}} '
    "with one entry for each candidate label given.")


def _parse(raw: str) -> dict:
    m = re.search(r"\{.*\}", raw, re.DOTALL)
    try:
        return json.loads(m.group(0)).get("grades", {}) if m else {}
    except (json.JSONDecodeError, AttributeError):
        return {}


def grade(items: list[dict], ask) -> list[dict]:
    out = []
    for it in items:
        cands = {k: v for k, v in (it.get("translations") or {}).items() if v}
        if not cands:
            out.append({"id": it["id"], "grades": {}})
            continue
        user = f"SOURCE:\n{it['source']}\n\nCANDIDATES:\n" + "\n".join(f"[{k}] {v}" for k, v in sorted(cands.items()))
        g: dict = {}
        for _ in range(2):  # one retry when the answer is not usable
            g = _parse(ask(SYSTEM, user))
            if set(cands) <= set(g):
                break
        clean = {}
        for k in sorted(cands):
            e = g.get(k) or {}
            ok = isinstance(e.get("meaning"), int) and 1 <= e["meaning"] <= 5
            clean[k] = {"meaning": e["meaning"] if ok else None, "item_error": bool(e.get("item_error")),
                        "terms_error": bool(e.get("terms_error")), "note": str(e.get("note", ""))[:200]}
        out.append({"id": it["id"], "grades": clean})
    return out


def summary(items: list[dict], graded: list[dict]) -> str:
    labels = sorted({k for it in items for k in (it.get("translations") or {})})
    rows = ["| label | graded | null (skipped) | mean meaning | meaning ≤ 2 | item errors | terms errors |", "|---|---|---|---|---|---|---|"]
    for lab in labels:
        gs = [g["grades"][lab] for g in graded if lab in g["grades"]]
        ms = [x["meaning"] for x in gs if x["meaning"] is not None]
        skipped = sum(1 for it in items if not (it.get("translations") or {}).get(lab))
        mean = f"{sum(ms) / len(ms):.2f}" if ms else "n/a"
        rows.append(f"| {lab} | {len(ms)} | {skipped} | {mean} | {sum(1 for m in ms if m <= 2)} | "
                    f"{sum(x['item_error'] for x in gs)} | {sum(x['terms_error'] for x in gs)} |")
    return ("# Blind translation grade (Haiku, FW33)\n\nGraded blind: the grader saw labels A/B/C, never model names. "
            "One run, one grader: indicative only.\n\n" + "\n".join(rows) + "\n")


def main() -> None:
    from molbhav.world.judge_driver import _ask_model

    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="inp", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    src = Path(a.inp)
    if src.name == "results.json":
        raise SystemExit("refusing results.json: it holds the key")
    items = json.loads(src.read_text())
    graded = grade(items, lambda s, u: _ask_model(s, u, "world-fw33", max_tokens=700))
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "grades.json").write_text(json.dumps(graded, indent=1, ensure_ascii=False))
    (out / "SUMMARY.md").write_text(summary(items, graded))
    print((out / "SUMMARY.md").read_text())


if __name__ == "__main__":
    main()
