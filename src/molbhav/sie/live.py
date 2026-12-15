"""Start SIE for a live session with one setting.

    MOLBHAV_SIE_MODE=live        (the live worker sets this before its first SIE call)
    from molbhav.sie.live import start; info = start()

Live mode routes whisper, docling and photo OCR (LightOnOCR-3-4B) to SIE Serverless when SIE_API_KEY is
in .env (metered, stops at `serverless.stop_usd()`, local fallback) and keeps the text-turn models (gliclass-ultra, bge-m3,
bge-reranker) warm on the local container, so a supplier text turn never restarts it. `start()` warms
that set once, registers the session (`run_id`) so measurements yield, and reports what runs where; call
`stop(run_id)` at the end. In live mode a call to a resident light model takes no lock, and a heavy
read on the local container is refused (it would evict the warm set): Serverless or ask in writing. The measured path is unchanged unless MOLBHAV_SIE_MODE=live.
"""

from __future__ import annotations

import os
import threading

from molbhav.sie import Sie
from molbhav.sie import serverless as sl
from molbhav.sie.warm import TEXT_TURN_MODELS, keep_warm


def plan() -> dict:
    """What runs where in this process (no call is made)."""
    route = sl.route() if sl.enabled() else {}
    return {
        "mode": "live" if sl.live_mode() else "measured",
        "serverless": route,
        "local_warm": TEXT_TURN_MODELS,
        "stop_usd": sl.stop_usd(),
        "key_present": bool(os.environ.get("SIE_API_KEY") or _key()),
    }


def _key() -> str | None:
    from molbhav.sie.client import _load_dotenv_key

    return _load_dotenv_key()


def start(background: bool = False, client: Sie | None = None, run_id: str | None = None) -> dict:
    """Warm the local text set and return `plan()` plus the warm-up seconds per model. With
    background=True the warm-up runs in a thread and `warm_up_s` is filled in when it is done."""
    if run_id:  # tell measurements to yield until stop(run_id) (molbhav.sie.book)
        from molbhav.sie import book

        book.live_start(run_id)
    if sl.live_mode() and (os.environ.get("SIE_API_KEY") or _key()):
        os.environ.setdefault("MOLBHAV_INTENT_MODEL", "serverless-chat")  # eval held-back: Gemma 59/60 vs GLiClass 48/60
        os.environ.setdefault("MOLBHAV_GUARD_MODEL", "serverless-chat")  # eval held-back: 40/40 bad blocked, 0/40 good blocked
        # the inbound screen (MOLBHAV_SCREEN_MODEL) stays off until eval's F3 passes
    info = plan()
    info["guard_model"] = os.environ.get("MOLBHAV_GUARD_MODEL") or "gliclass (local)"
    info["intent_model"] = os.environ.get("MOLBHAV_INTENT_MODEL") or "gliclass (local)"
    info["warm_up_s"] = None
    s = client or Sie()

    def go() -> None:
        info["warm_up_s"] = {k: round(v, 1) for k, v in keep_warm(s).items()}

    if background:
        threading.Thread(target=go, daemon=True, name="sie-warm").start()
    else:
        go()
    return info


def stop(run_id: str) -> None:
    """The live session ended: measurements may continue."""
    from molbhav.sie import book

    book.live_end(run_id)
