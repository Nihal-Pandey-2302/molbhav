"""Routing of Molbhav's SIE models to SIE Serverless when a key is present.

With `SIE_API_KEY` set (in `.env`) and routing on (`MOLBHAV_SIE_MODE=live`, or SIE_SERVERLESS=on), the client sends the models in ROUTE to
https://api.superlinked.com under the Serverless model id given here, meters every call (credits ->
dollars at $0.00001 per credit, recorded with `eval.spend.record_sie`), stops sending at the $15 stop
(`spend.sie_stop_reached`), and falls back to the local container when a Serverless call fails. A model
not in ROUTE always runs locally. `SIE_SERVERLESS=off` turns routing off even in live mode; without live mode a key alone changes nothing.

ROUTE comes from the public model catalogue (https://superlinked.com/models, "On Serverless", read
2026-12-13; regenerate with `python -m molbhav.sie.serverless_models`). Serverless serves bge-m3,
docling, gliner2, whisper-large-v3-turbo, LightOnOCR, GLM-OCR, Qwen3-Reranker and Qwen3Guard-Gen-4B; it
does NOT serve PaddleOCR-VL, bge-reranker-v2-m3, gliclass-multilang-ultra/edge or Qwen3Guard-Gen-0.6B.
Substitutes are listed so the pipeline still reads and matches; the measured local configuration is
unchanged and the substitutes have not been scored (eval does that before they are switched on).
"""

from __future__ import annotations

import contextlib
import os

SERVERLESS_URL = "https://api.superlinked.com"
USD_PER_CREDIT = 0.00001  # "One credit is worth $0.00001" (SIE docs, FAQ)

# local model id -> the same model on Serverless: routed as soon as a key exists
SAME: dict[str, str] = {
    "openai/whisper-large-v3-turbo": "openai/whisper-large-v3-turbo",
    "docling": "docling",
    "fastino/gliner2-large-v1": "fastino/gliner2-large-v1",
    "BAAI/bge-m3": "BAAI/bge-m3",
    "Qwen/Qwen3Guard-Gen-4B": "Qwen/Qwen3Guard-Gen-4B",  # chat guard; not in the local catalogue
}
# local model id -> a different model: the local one is not on Serverless. Unscored, so routed only
# with SIE_SERVERLESS_SUBSTITUTES=on (eval measures them first).
SUBSTITUTE: dict[str, str] = {
    "PaddlePaddle/PaddleOCR-VL-1.5:transformers": "lightonai/LightOnOCR-3-4B",
    "BAAI/bge-reranker-v2-m3": "Qwen/Qwen3-Reranker-4B",  # SIE advisor pick: ties bge on wide dev (97.0%), 0.34 s vs 2.46 s at 3 at once (FS20)
}
ROUTE: dict[str, str] = {**SAME, **SUBSTITUTE}  # everything the probe tries


SUBSTITUTE_ALIAS = {
    "ocr": "PaddlePaddle/PaddleOCR-VL-1.5:transformers",  # LightOnOCR-3-4B read more numbers on dev slips
    "rerank": "BAAI/bge-reranker-v2-m3",  # 0.6B matched worse (79% top-1 vs 87%); the 4B ties (97.0% wide dev), see bench/results/advisor-latency-2026-12-14
}


# live mode, local model not resident: a stand-in so the turn does not wait for a load. Scored worse
# (reranker: 79% top-1 vs 87%), so only used while the local model is not loaded.
LIVE_STANDIN: dict[str, str] = {"BAAI/bge-reranker-v2-m3": "Qwen/Qwen3-Reranker-0.6B"}


def route() -> dict[str, str]:
    """What the client routes now: identical models always; a substitute only if named in
    SIE_SERVERLESS_SUBSTITUTES (comma list of `ocr`, `rerank`, or a local model id; `on` = all)."""
    default = (
        "ocr" if live_mode() else ""
    )  # live mode: photo OCR on LightOnOCR (reads more numbers)
    raw = os.environ.get("SIE_SERVERLESS_SUBSTITUTES", default)
    want = {x.strip() for x in raw.split(",") if x.strip()}
    chosen = {
        SUBSTITUTE_ALIAS.get(w, w): SUBSTITUTE[SUBSTITUTE_ALIAS.get(w, w)]
        for w in want
        if SUBSTITUTE_ALIAS.get(w, w) in SUBSTITUTE
    }
    if "on" in want:
        chosen = dict(SUBSTITUTE)
    return {**SAME, **chosen}


# local models with no Serverless equivalent that keeps the measured behaviour; they stay local
LOCAL_ONLY = [
    "knowledgator/gliclass-multilang-ultra",  # intent and guard (Serverless has gliclass-instruct-large)
    "knowledgator/gliclass-multilang-edge",
    "Qwen/Qwen3Guard-Gen-0.6B",  # Serverless has Qwen3Guard-Gen-4B
]


def live_mode() -> bool:
    """One setting for a live session: MOLBHAV_SIE_MODE=live. It turns Serverless routing on (whisper,
    docling, photo OCR) and tells the worker to keep the local text set warm (`sie.live.start`)."""
    if os.environ.get("MOLBHAV_SIE_MODE", "") == "live":
        return True
    from molbhav.sie import book

    return book.is_live_process()  # a process that registered a live session is live


def enabled() -> bool:
    """SIE_SERVERLESS=on routes, off never routes; the default (auto) routes only in live mode, so a
    key in .env cannot change a measured run."""
    mode = os.environ.get("SIE_SERVERLESS", "auto")
    return mode == "on" or (mode == "auto" and live_mode())


def usd(credits: int | None) -> float | None:
    return (
        None
        if credits is None
        else credits * float(os.environ.get("SIE_USD_PER_CREDIT", USD_PER_CREDIT))
    )


def stop_usd() -> float:
    """The Serverless stop: SIE_STOP_USD if set (the coordinator lowered it to $10 on the $20 starter
    credit), else the ledger's default ($15, CLAUDE.md rule 9)."""
    try:
        from molbhav.eval import spend

        default = spend.SIE_STOP_USD
    except ImportError:
        default = 15.0
    return float(os.environ.get("SIE_STOP_USD", default))


_SPENT_TTL_S = 5.0  # re-reading the ledger (33k lines) took ~0.9 s and ran before EVERY Serverless call: FS23 latency finding
_spent_cache: dict = {"t": 0.0, "usd": 0.0, "since": 0.0}


def spent_usd() -> float:
    """Serverless spend so far: the ledger total, re-read at most every few seconds, plus what this process recorded since."""
    import time

    now = time.time()
    if _spent_cache["t"] and now - _spent_cache["t"] < _SPENT_TTL_S:
        return _spent_cache["usd"] + _spent_cache["since"]
    try:
        from molbhav.eval import spend

        usd = spend.total(stream="sie")
    except ImportError:
        return 0.0
    _spent_cache.update(t=now, usd=usd, since=0.0)
    return usd


def chat_credits(out: dict) -> int | None:
    """Credits a chat completion cost: `usage.credits_charged` (also header x-sie-credits-debited)."""
    u = out.get("usage") or {}
    c = u.get("credits_charged")
    return int(float(c)) if c is not None else None


def budget_ok() -> bool:
    """False once Serverless spend reached the stop."""
    try:
        return spent_usd() < stop_usd()
    except ImportError:  # eval not present: no ledger to read, allow
        return True
    except Exception as e:  # noqa: BLE001 - an accounting error must never end a live session
        global _budget_warned
        if not _budget_warned:
            _budget_warned = True
            import logging

            logging.getLogger(__name__).warning("Serverless budget unknown (%s: %s): not spending on Serverless", type(e).__name__, e)
        return False  # the total could not be read: do not spend; callers take their local or fallback path


_budget_warned = False


def record(run_id: str, model: str, cost: float | None) -> None:
    if cost is None:
        return
    with contextlib.suppress(Exception):  # the ledger must never break a call that already succeeded (no eval module: nothing to record)
        from molbhav.eval import spend

        spend.record_sie(run_id, model, cost, calls=1, label="serverless")
        _spent_cache["since"] += cost
