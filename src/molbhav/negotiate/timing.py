"""Wall time per phase of a turn. Phases add up inside one turn (a turn = one supplier reply in,
the agent's decision and messages out). Code calls `timed("phase")`; the runner opens a turn with
`begin_turn()` and reads it with `end_turn()`. Outside a turn it records nothing."""

from __future__ import annotations

import time
from collections import defaultdict
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from statistics import median

PHASES = ("wait_supplier", "read", "intent", "extract", "match", "decide", "draft", "claim_check",
          "guard")
_turn: ContextVar[dict | None] = ContextVar("molbhav_turn", default=None)


def begin_turn() -> dict:
    d: dict = defaultdict(float)
    _turn.set(d)
    return d


def end_turn() -> dict[str, float]:
    d = _turn.get()
    _turn.set(None)
    return {k: round(v, 3) for k, v in (d or {}).items()}


@contextmanager
def timed(phase: str) -> Iterator[None]:
    d = _turn.get()
    t = time.perf_counter()
    try:
        yield
    finally:
        if d is not None:
            d[phase] += time.perf_counter() - t


@contextmanager
def exclusive(phase: str, nested: tuple[str, ...] = ("draft", "claim_check", "guard")) -> Iterator[None]:
    """Time `phase` without what other phases recorded inside it (decide = step minus drafting)."""
    d = _turn.get()
    before = sum(d.get(k, 0.0) for k in nested) if d is not None else 0.0
    t = time.perf_counter()
    try:
        yield
    finally:
        if d is not None:
            inner = sum(d.get(k, 0.0) for k in nested) - before
            d[phase] += max(time.perf_counter() - t - inner, 0.0)


def add(phase: str, seconds: float) -> None:
    d = _turn.get()
    if d is not None:
        d[phase] += seconds


def summarize(turns: list[dict]) -> dict:
    """Per phase: total, median and max over the turns that had it; plus the turn totals."""
    out: dict = {"turns": len(turns), "phases": {}}
    names = sorted({k for t in turns for k in t})
    for k in names:
        vals = [t[k] for t in turns if k in t]
        out["phases"][k] = {"n": len(vals), "total_s": round(sum(vals), 3),
                            "median_s": round(median(vals), 3), "max_s": round(max(vals), 3)}
    totals = [sum(v for k, v in t.items() if k != "wait_supplier") for t in turns]
    if totals:
        out["turn_s"] = {"median": round(median(totals), 3), "max": round(max(totals), 3),
                         "total": round(sum(totals), 3)}
    return out
