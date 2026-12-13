"""`python -m molbhav.agent.live.worker <run_dir>`: runs one live session to its end."""

from __future__ import annotations

import json
import sys
from pathlib import Path


def _load_env(root: Path) -> None:
    """Read KEY=VALUE lines of the repo's .env into the environment (never printed)."""
    import os

    f = root / ".env"
    if not f.exists():
        return
    for ln in f.read_text().splitlines():
        if "=" in ln and not ln.lstrip().startswith("#"):
            k, v = ln.split("=", 1)
            if v.strip():
                os.environ.setdefault(k.strip(), v.strip().strip("\"'"))


def main(argv: list[str] | None = None) -> int:
    from molbhav.agent.live.session import LiveSession

    _load_env(Path(__file__).resolve().parents[4])

    d = Path((argv or sys.argv[1:])[0])
    request = json.loads((d / "request.json").read_text())
    try:
        from molbhav.sie.book import live_end, live_start
    except ImportError:  # booking is sie's convenience: a session runs without it
        live_start = live_end = lambda run_id: None
    live_start(d.name)
    try:
        status = LiveSession(d, request).run()
    finally:
        live_end(d.name)
    return 0 if status in ("done", "stopped") else 1


if __name__ == "__main__":
    raise SystemExit(main())
