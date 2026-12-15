"""Keep the text-turn models resident so a supplier text turn never restarts the container.

Measured (bench/results/sie-latency-*): the models a text turn needs (gliclass-multilang-ultra for
intent and the guard, bge-m3 and bge-reranker-v2-m3 for item matching) fit together under the 14 GB
cap. Voice, photo and PDF reads (whisper ~10 GB, PaddleOCR-VL, docling) do not fit beside them:
the client unloads everything (a restart, about 8 s) before one, and the text set must be warmed
again afterwards. `keep_warm()` loads whatever is missing and returns the seconds each model took;
the live session calls it after any heavy read and at start.
"""

from __future__ import annotations

import contextlib
import os
import time
from pathlib import Path

from molbhav.sie import Sie

TEXT_TURN_MODELS = [
    "knowledgator/gliclass-multilang-ultra",
    "BAAI/bge-m3",
    "BAAI/bge-reranker-v2-m3",
]


def _probe(s: Sie, model: str) -> None:
    if "bge-m3" in model:
        s.encode(model, ["warm"], output_types=["dense"])
    elif "reranker" in model:
        s.score(model, "warm", ["a", "b"])
    else:
        s.extract(model, "warm", labels=["quote", "counter"])


def touch_local(local: Sie | None = None, models: list[str] | None = None) -> dict[str, float]:
    """Keep the LOCAL copies of the text-turn models loaded and un-evicted. In live routing `keep_warm` goes through
    the routed client, so bge-m3 and the reranker are probed on Serverless and their local copies (the fallback behind
    the Serverless deadline) never load; and the container's idle evictor (600 s) unloads a model nobody calls, which a
    residency check does not count as a call. So every tick makes one real tiny call to each model on a local-only
    client. Local calls are free; about 5 s each when a model has to load, milliseconds when it is warm."""
    local = local or Sie(local_only=True)
    out: dict[str, float] = {}
    for m in models or TEXT_TURN_MODELS:
        t = time.time()
        try:
            with _one_warmer():  # several sessions start together: one warm-up at a time
                _probe(local, m)
        except Exception as e:  # noqa: BLE001 - e.g. no room without a restart: the tick goes on to the next model
            out[m] = -1.0
            print(f"[warm] local {m.split('/')[-1]} not touched: {type(e).__name__}", flush=True)
            continue
        out[m] = time.time() - t
    return out


def keep_warm(s: Sie | None = None, models: list[str] | None = None) -> dict[str, float]:
    """Make each model resident (a tiny call; the client's admission check makes room first).
    Returns {model: seconds}; a model already resident costs a few milliseconds."""
    from molbhav.sie.client import is_resident

    s = s or Sie()
    out: dict[str, float] = {}
    for m in models or TEXT_TURN_MODELS:
        t = time.time()
        if not is_resident(m):
            with _one_warmer():  # five sessions start together: the first loads the model, the rest find it resident
                if not is_resident(m):
                    _probe(s, m)
        out[m] = time.time() - t
    return out


@contextlib.contextmanager
def _one_warmer():
    """One warm-up at a time across processes (an flock). Without it every session probed the model while the first was still
    loading, and four of five waited about 6 s in the container's queue (FS36: the five "gliclass" calls at session start)."""
    import fcntl

    path = Path(os.environ.get("MOLBHAV_WARM_LOCK", Path.home() / ".cache" / "molbhav" / "warm.lock"))
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)
