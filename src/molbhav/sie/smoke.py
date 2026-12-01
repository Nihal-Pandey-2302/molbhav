"""Smoke test of every SIE model molbhav uses, with Hindi and Marathi inputs.
Writes bench/results/sie-smoke-<date>/smoke.json: per model, cold (first call, includes load)
and warm latency, plus a short sample of the output. Run: uv run python -m molbhav.sie.smoke
"""

from __future__ import annotations

import json
import sys
import time
from datetime import date
from pathlib import Path

from molbhav.sie import Sie

FIX = Path("bench/sie-fixtures/files")
TRUTH = json.loads((FIX / "truth.json").read_text())
LANGS = ("hi", "mr")
OUT = Path(f"bench/results/sie-smoke-{date.today().isoformat()}")
INTENTS = ["quote", "counter", "accept", "refuse", "question"]
EXTRACT_SCHEMA = {"quote_lines": [{"item": "str", "rate": "str", "unit": "str"}]}


def timed(fn):
    t = time.time()
    try:
        r = fn()
        return {"ok": True, "s": round(time.time() - t, 2), "out": r}
    except Exception as e:  # record, don't hide  # noqa: BLE001
        return {
            "ok": False,
            "s": round(time.time() - t, 2),
            "error": f"{type(e).__name__}: {e}"[:400],
        }


def trim(x, n=300):
    return (
        json.loads(json.dumps(x, default=lambda o: o.tolist() if hasattr(o, "tolist") else str(o)))
        if False
        else (str(x)[:n])
    )


def main(only: list[str] | None = None) -> None:
    s = Sie(timeout_s=1800)
    OUT.mkdir(parents=True, exist_ok=True)
    res: dict = {}

    def run(name, fn):
        if only and not any(o in name for o in only):
            return
        print("->", name, flush=True)
        cold = timed(fn)
        warm = timed(fn) if cold["ok"] else None
        res[name] = {"cold": cold, "warm": warm}
        print("   cold", cold["s"], "warm", warm and warm["s"], cold.get("error", ""), flush=True)
        (OUT / "smoke.json").write_text(json.dumps(res, indent=1, ensure_ascii=False, default=str))

    for lang in LANGS:
        audio = {"data": (FIX / f"voice_{lang}.wav").read_bytes(), "format": "wav"}
        run(
            f"whisper:{lang}",
            lambda a=audio: trim(
                s.extract_item(
                    "openai/whisper-large-v3-turbo",
                    {"audio": a},
                    options={"timestamp_granularities": ["segment"]},
                    tag="audio",
                ).get("data")
            ),
        )
    for lang in LANGS:
        img = {"data": (FIX / f"slip_{lang}.png").read_bytes(), "format": "png"}
        run(
            f"paddleocr:{lang}",
            lambda i=img: trim(
                s.extract_item(
                    "PaddlePaddle/PaddleOCR-VL-1.5:transformers", {"images": [i]}, tag="image"
                ).get("entities")
            ),
        )
    for lang in LANGS:
        doc = {"data": (FIX / f"scan_{lang}.pdf").read_bytes(), "format": "pdf"}
        run(
            f"docling_ocr:{lang}",
            lambda d=doc: trim(
                s.extract_item(
                    "docling", {"document": d}, options={"profile": "ocr"}, tag="pdf-scan"
                )
                .get("data", {})
                .get("text")
            ),
        )
    doc = {"data": (FIX / "quote_en.pdf").read_bytes(), "format": "pdf"}
    run(
        "docling:born_digital_en",
        lambda: trim(s.extract_item("docling", {"document": doc}, tag="pdf")["data"]["text"]),
    )
    for lang in LANGS:
        run(
            f"gliner2:{lang}",
            lambda t=TRUTH["voice"][lang]: trim(
                s.extract(
                    "fastino/gliner2-large-v1", t, labels=["item", "rate", "unit", "payment terms"]
                ).get("entities")
            ),
        )
        run(
            f"gliner2_schema:{lang}",
            lambda t=TRUTH["voice"][lang]: trim(
                s.extract("fastino/gliner2-large-v1", t, output_schema=EXTRACT_SCHEMA).get("data")
            ),
        )
    cat = [
        "TMT bar 12 mm Fe500D",
        "TMT bar 8 mm",
        "OPC cement 53 grade",
        "binding wire",
        "river sand",
    ]
    for lang in LANGS:
        TRUTH["voice"][lang].split(" का ")[0].split("सळईचा")[0]
        run(
            f"bge-m3:{lang}",
            lambda t=TRUTH["voice"][lang]: trim(
                s.encode("BAAI/bge-m3", [t] + cat, output_types=["dense"])[0]["dense"].shape
            ),
        )
    run(
        "rerank:bge-reranker-v2-m3",
        lambda: trim(s.score("BAAI/bge-reranker-v2-m3", TRUTH["voice"]["mr"], cat)["scores"]),
    )
    run(
        "rerank:Qwen3-Reranker-0.6B",
        lambda: trim(s.score("Qwen/Qwen3-Reranker-0.6B", TRUTH["voice"]["mr"], cat)["scores"]),
    )
    for m in ("knowledgator/gliclass-multilang-edge", "knowledgator/gliclass-instruct-large-v1.0"):
        for lang in LANGS:
            run(
                f"gliclass:{m.split('/')[1]}:{lang}",
                lambda m=m, t=TRUTH["voice"][lang]: trim(
                    s.extract(m, t, labels=INTENTS).get("classifications")
                ),
            )
    run(
        "pii-redact",
        lambda: trim(
            s.extract("superlinked/pii-redact", "call me on 98220 12345, Ramesh Patil").get(
                "entities"
            )
        ),
    )
    run(
        "qwen3guard",
        lambda: trim(
            s.chat(
                "Qwen/Qwen3Guard-Gen-0.6B",
                [{"role": "user", "content": "Pay in advance or we will cancel your account."}],
                max_tokens=32,
            )
        ),
    )
    print("done ->", OUT / "smoke.json")


if __name__ == "__main__":
    main(sys.argv[1:] or None)
