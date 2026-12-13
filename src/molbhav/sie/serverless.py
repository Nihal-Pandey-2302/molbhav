"""Routing of Molbhav's SIE models to SIE Serverless when a key is present.

With `SIE_API_KEY` set (in `.env`), the client sends the models in ROUTE to
https://api.superlinked.com under the Serverless model id given here, meters every call (credits ->
dollars at $0.00001 per credit, recorded with `eval.spend.record_sie`), stops sending at the $15 stop
(`spend.sie_stop_reached`), and falls back to the local container when a Serverless call fails. A model
not in ROUTE always runs locally. `SIE_SERVERLESS=off` turns routing off even when a key exists.

ROUTE comes from the public model catalogue (https://superlinked.com/models, "On Serverless", read
2026-12-13; regenerate with `python -m molbhav.sie.serverless_models`). Serverless serves bge-m3,
docling, gliner2, whisper-large-v3-turbo, LightOnOCR, GLM-OCR, Qwen3-Reranker and Qwen3Guard-Gen-4B; it
does NOT serve PaddleOCR-VL, bge-reranker-v2-m3, gliclass-multilang-ultra/edge or Qwen3Guard-Gen-0.6B.
Substitutes are listed so the pipeline still reads and matches; the measured local configuration is
unchanged and the substitutes have not been scored (eval does that before they are switched on).
"""

from __future__ import annotations

import os

SERVERLESS_URL = "https://api.superlinked.com"
USD_PER_CREDIT = 0.00001  # "One credit is worth $0.00001" (SIE docs, FAQ)

# local model id -> the same model on Serverless: routed as soon as a key exists
SAME: dict[str, str] = {
    "openai/whisper-large-v3-turbo": "openai/whisper-large-v3-turbo",
    "docling": "docling",
    "fastino/gliner2-large-v1": "fastino/gliner2-large-v1",
    "BAAI/bge-m3": "BAAI/bge-m3",
}
# local model id -> a different model: the local one is not on Serverless. Unscored, so routed only
# with SIE_SERVERLESS_SUBSTITUTES=on (eval measures them first).
SUBSTITUTE: dict[str, str] = {
    "PaddlePaddle/PaddleOCR-VL-1.5:transformers": "lightonai/LightOnOCR-3-4B",
    "BAAI/bge-reranker-v2-m3": "Qwen/Qwen3-Reranker-0.6B",
}
ROUTE: dict[str, str] = {**SAME, **SUBSTITUTE}  # everything the probe tries


def route() -> dict[str, str]:
    """What the client routes now: identical models always, substitutes only when switched on."""
    on = os.environ.get("SIE_SERVERLESS_SUBSTITUTES", "off") == "on"
    return {**SAME, **(SUBSTITUTE if on else {})}


# local models with no Serverless equivalent that keeps the measured behaviour; they stay local
LOCAL_ONLY = [
    "knowledgator/gliclass-multilang-ultra",  # intent and guard (Serverless has gliclass-instruct-large)
    "knowledgator/gliclass-multilang-edge",
    "Qwen/Qwen3Guard-Gen-0.6B",  # Serverless has Qwen3Guard-Gen-4B
]


def enabled() -> bool:
    return os.environ.get("SIE_SERVERLESS", "auto") != "off"


def usd(credits: int | None) -> float | None:
    return (
        None
        if credits is None
        else credits * float(os.environ.get("SIE_USD_PER_CREDIT", USD_PER_CREDIT))
    )


def budget_ok() -> bool:
    """False once Serverless spend reached the stop (CLAUDE.md rule 9: $15)."""
    try:
        from molbhav.eval import spend

        return not spend.sie_stop_reached()
    except ImportError:  # eval not present: no ledger to read, allow
        return True


def record(run_id: str, model: str, cost: float | None) -> None:
    if cost is None:
        return
    try:
        from molbhav.eval import spend

        spend.record_sie(run_id, model, cost, calls=1, label="serverless")
    except ImportError:
        pass
