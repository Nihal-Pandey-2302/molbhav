"""`python -m molbhav.agent.live.worker <run_dir>`: runs one live session to its end."""

from __future__ import annotations

import json
import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    from molbhav.agent.live.session import LiveSession

    d = Path((argv or sys.argv[1:])[0])
    request = json.loads((d / "request.json").read_text())
    status = LiveSession(d, request).run()
    return 0 if status in ("done", "stopped") else 1


if __name__ == "__main__":
    raise SystemExit(main())
