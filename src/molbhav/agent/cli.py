"""`molbhav live run|stop`."""

from __future__ import annotations

import json
from pathlib import Path


def _run(a) -> int:
    from molbhav.agent.live import start

    rid = start(json.loads(Path(a.request).read_text()), a.root, a.run_id, foreground=True)
    print(rid)
    return 0


def _stop(a) -> int:
    from molbhav.agent.live import stop

    stop(a.run_id, a.root)
    return 0


def register(sub) -> None:
    p = sub.add_parser("live", help="live sessions: run an owner's request against suppliers")
    ls = p.add_subparsers(dest="live_cmd")
    r = ls.add_parser("run", help="run a request in the foreground")
    r.add_argument("--request", required=True)
    r.add_argument("--run-id")
    r.add_argument("--root")
    r.set_defaults(func=_run)
    s = ls.add_parser("stop", help="ask a running session to stop")
    s.add_argument("run_id")
    s.add_argument("--root")
    s.set_defaults(func=_stop)
