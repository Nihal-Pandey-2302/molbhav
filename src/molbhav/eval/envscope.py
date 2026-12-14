"""Scoped environment changes: set variables for the duration of a block and restore them after, so an eval command
run in-process (a test, a script) never leaks e.g. MOLBHAV_WORLD=wide into whatever runs next in the same process."""

from __future__ import annotations

import contextlib
import os
from collections.abc import Iterator


@contextlib.contextmanager
def scoped(
    set_: dict[str, str] | None = None, default: dict[str, str] | None = None
) -> Iterator[None]:
    """`set_` overrides, `default` only fills variables that are unset; both are undone on exit."""
    want = {**(default or {}), **(set_ or {})}
    saved = {k: os.environ.get(k) for k in want}
    try:
        for k, v in (default or {}).items():
            os.environ.setdefault(k, v)
        for k, v in (set_ or {}).items():
            os.environ[k] = v
        yield
    finally:
        for k, old in saved.items():
            if old is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = old
