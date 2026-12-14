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
