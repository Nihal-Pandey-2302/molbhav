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
_spans: ContextVar[list | None] = ContextVar("molbhav_spans", default=None)  # FA33: (phase, start, end) in turn seconds
_t0: ContextVar[float] = ContextVar("molbhav_t0", default=0.0)


def begin_turn() -> dict:
    d: dict = defaultdict(float)
    _turn.set(d)
    _spans.set([])
    _t0.set(time.perf_counter())
    return d


def end_turn() -> dict[str, float]:
    d = _turn.get()
    _turn.set(None)
    return {k: round(v, 3) for k, v in (d or {}).items()}


def spans() -> list:
    """The turn's spans so far, [(phase, start_s, end_s)] from the turn's first instant; read before end_turn."""
    return [(p, round(a, 3), round(b, 3)) for p, a, b in (_spans.get() or [])]


def mark(phase: str, t_start: float, t_end: float) -> None:
    """A span measured by the caller (perf_counter values), e.g. a wait inside a lock."""
    sp = _spans.get()
    if sp is not None:
        sp.append((phase, t_start - _t0.get(), t_end - _t0.get()))


@contextmanager
def timed(phase: str) -> Iterator[None]:
    d = _turn.get()
    sp = _spans.get()
    t = time.perf_counter()
    try:
        yield
    finally:
        t1 = time.perf_counter()
        if d is not None:
            d[phase] += t1 - t
        if sp is not None:
            sp.append((phase, t - _t0.get(), t1 - _t0.get()))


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
