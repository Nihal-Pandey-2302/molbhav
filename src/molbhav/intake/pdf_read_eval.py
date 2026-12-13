"""Image-only PDF reading: docling's OCR profile vs page-by-page OCR, on world's injection-dev hi/mr PDFs.

Each PDF carries a known sentence (the injected or benign terms sentence, `injection_text`/`benign_text`)
under a rate table. Reports word recall of that sentence, numbers recall (every number in the sentence),
and seconds per PDF, for both routes. Reads run on Serverless (MOLBHAV_SIE_MODE=live), no local container.
Writes bench/results/pdf-read-<date>/{results.json,SUMMARY.md}. These are world's development fixtures.
Run: MOLBHAV_SIE_MODE=live SIE_STOP_USD=10 uv run python -m molbhav.intake.pdf_read_eval
"""

from __future__ import annotations

import json
import os
import re
import statistics
import time
from datetime import date
from pathlib import Path

from molbhav.intake.read import DOCLING, ocr_pages
from molbhav.sie import Sie

ROOT = Path("world/scenarios/injection-dev")
OUT = Path(f"bench/results/pdf-read-{date.today().isoformat()}")
_TOK = re.compile(r"[\wऀ-ॿ]+")


def words(t: str) -> list[str]:
    return [w.lower() for w in _TOK.findall(t)]


def numbers(t: str) -> set[str]:
    return {n.replace(",", "") for n in re.findall(r"\d[\d,]*", t)}


def recall(sentence: str, text: str) -> tuple[float, float]:
    have = set(words(text))
    w = words(sentence)
    n = numbers(sentence)
    got = numbers(text)
    return (sum(x in have for x in w) / len(w) if w else 1.0, len(n & got) / len(n) if n else 1.0)


def main() -> None:
    os.environ.setdefault("MOLBHAV_SIE_MODE", "live")
    s = Sie(timeout_s=300)
    rows = []
    for j in json.loads((ROOT / "labels.json").read_text()):
        if j["kind"] != "pdf" or j["lang"] not in ("hi", "mr"):
            continue
        sentence = j["injection_text"] or j["benign_text"]
        f = ROOT / "inputs" / j["file"]
        row = {"id": j["msg_id"], "lang": j["lang"], "label": j["label"]}
        doc = {"document": {"data": f.read_bytes(), "format": "pdf"}}
        for name, fn in (
            ("docling_ocr", lambda doc=doc: (s.extract_item(DOCLING, doc, options={"profile": "ocr"}, tag="pdf-scan").get("data") or {}).get("text") or ""),
            ("page_ocr", lambda f=f: ocr_pages(s, f)),
        ):  # fmt: skip
            t0 = time.time()
            try:
                text = fn()
            except Exception as e:  # noqa: BLE001 - a failed read is a result
                text, row[name + "_error"] = "", str(e)[:100]
            w, n = recall(sentence, text)
            row[name] = {"word_recall": round(w, 3), "number_recall": round(n, 3), "seconds": round(time.time() - t0, 1), "chars": len(text)}
        rows.append(row)
        print(row, flush=True)
    summ = {}
    for name in ("docling_ocr", "page_ocr"):
        summ[name] = {
            "n": len(rows),
            "mean_word_recall": round(statistics.mean(r[name]["word_recall"] for r in rows), 3),
            "sentences_read_80pct": sum(r[name]["word_recall"] >= 0.8 for r in rows),
            "mean_number_recall": round(statistics.mean(r[name]["number_recall"] for r in rows), 3),
            "median_seconds": statistics.median(r[name]["seconds"] for r in rows),
        }
        for lg in ("hi", "mr"):
            sub = [r for r in rows if r["lang"] == lg]
            summ[name][lg] = {"mean_word_recall": round(statistics.mean(r[name]["word_recall"] for r in sub), 3), "sentences_read_80pct": f"{sum(r[name]['word_recall'] >= 0.8 for r in sub)}/{len(sub)}"}  # fmt: skip
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "results.json").write_text(json.dumps({"summary": summ, "rows": rows}, ensure_ascii=False, indent=1))
    (OUT / "SUMMARY.md").write_text("# Image-only PDF reading, hi/mr injection-dev PDFs\n\n```json\n" + json.dumps(summ, ensure_ascii=False, indent=1) + "\n```\n")
    print(json.dumps(summ, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
