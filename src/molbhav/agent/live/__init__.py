"""Live sessions: `start(request)` runs one owner's request in a detached worker; the console
follows `<root>/<run_id>/run.db`."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path

from molbhav.store import Store


def live_root(root: str | Path | None = None) -> Path:
    return Path(root or os.environ.get("MOLBHAV_LIVE_DIR") or Path.home() / ".cache/molbhav/live")


def start(request: dict, root: str | Path | None = None, run_id: str | None = None,
          foreground: bool = False) -> str:
    """Create the session folder and `run.db` (status `starting`) and run the worker, detached
    unless `foreground`. Returns the run id at once."""
    rid = run_id or f"live-{datetime.now(UTC):%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:4]}"
    d = live_root(root) / rid
    (d / "uploads").mkdir(parents=True, exist_ok=True)
    (d / "request.json").write_text(json.dumps(request, indent=2, ensure_ascii=False))
    s = Store(d / "run.db", rid, live=True)
    s.set_session(status="starting", phase="starting", since=datetime.now(UTC).isoformat())
    s.close()
    cmd = [sys.executable, "-m", "molbhav.agent.live.worker", str(d)]
    env = {**os.environ, "SIE_USAGE_PATH": str(d / "sie_usage.jsonl"),
           "MOLBHAV_SPEND_LEDGER": str(d / "spend.jsonl"), "MOLBHAV_LIVE_DIR": str(live_root(root))}
    if foreground:
        subprocess.run(cmd, env=env, check=False)
    else:
        log = (d / "worker.log").open("ab")
        subprocess.Popen(cmd, env=env, stdout=log, stderr=log, start_new_session=True)
    return rid


def stop(run_id: str, root: str | Path | None = None) -> None:
    s = Store(live_root(root) / run_id / "run.db", run_id, live=True)
    s.set_session(stop_requested=1)
    s.close()
