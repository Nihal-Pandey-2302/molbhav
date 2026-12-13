"""Process-level SIE state a test can leak into later tests, and one call to put it back: the "this process is live" flag
(`book._SELF`), the resident-model cache, the warming flag and the thread-local lock markers. Tests call `reset()` in a
fixture (tests/sie/conftest.py does, for every test); any other test directory that starts a live session can too."""

from __future__ import annotations


def reset() -> None:
    from molbhav.sie import book
    from molbhav.sie import client as c

    from molbhav.eval import spend

    spend._CACHE.clear()
    book._SELF.clear()
    c._resident_seen.clear()
    for tl in (c._warming, c._held, c._lockinfo):
        tl.__dict__.clear()


def skip_instead_of_yielding(monkeypatch) -> None:
    """A test that does a real SIE read while live sessions are registered would wait in `book.checkpoint` (up to an hour).
    Make it skip at once with the reason; with no live session registered nothing changes."""
    import pytest

    from molbhav.sie import book

    real = book.checkpoint

    def checkpoint(*a, **k):
        live = book.live_active()
        if live:
            pytest.skip(f"real SIE read while live session(s) are registered: {[x['run_id'] for x in live]} (run after they end)")
        return real(*a, **k)

    monkeypatch.setattr(book, "checkpoint", checkpoint)
