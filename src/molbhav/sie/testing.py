"""Process-level SIE state a test can leak into later tests, and one call to put it back: the "this process is live" flag
(`book._SELF`), the resident-model cache, the warming flag and the thread-local lock markers. Tests call `reset()` in a
fixture (tests/sie/conftest.py does, for every test); any other test directory that starts a live session can too."""

from __future__ import annotations


def reset() -> None:
    from molbhav.sie import book
    from molbhav.sie import client as c

    from molbhav.sie import serverless as sl

    sl._spent_cache.update(t=0.0, usd=0.0, since=0.0)
    book._SELF.clear()
    c._resident_seen.clear()
    for tl in (c._warming, c._held, c._lockinfo):
        tl.__dict__.clear()
