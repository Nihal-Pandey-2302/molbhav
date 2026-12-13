"""`molbhav live run|stop`."""

from __future__ import annotations

import json
from pathlib import Path


def _run(a) -> int:
    from molbhav.agent.live import start

    rid = start(json.loads(Path(a.request).read_text()), a.root, a.run_id, foreground=True)
    print(rid)
    return 0


def _fuzz(a) -> int:
    import json as _j
    from pathlib import Path as _P

    from molbhav.agent.live import fuzz

    sm = fuzz.main(_P(a.cases), _P(a.out), a.limit, a.cats, _j.loads(a.settings or "{}"))
    print(_j.dumps(sm))
    return 0


def _reset(a) -> int:
    from molbhav.agent.live import reset

    found = reset(a.root, dry_run=True)
    print(f"root {found['root']}: {len(found['sessions'])} session folders, owner.db "
          f"{'present' if found['owner_db'] else 'absent'}")
    if not (found["sessions"] or found["owner_db"]):
        return 0
    if not a.yes and input("remove them and restore world history? [y/N] ").strip().lower() != "y":
        print("nothing removed")
        return 1
    reset(a.root)
    print("reset: owner history is back to world/history.json")
    return 0


def _load(a) -> int:
    import json as _j
    from pathlib import Path as _P

    from molbhav.agent.live import load

    req = _j.loads(_P(a.request).read_text()) if a.request else None
    rep = load.run(a.n, _P(a.root), _P(a.out), req, a.timeout, _j.loads(a.settings or "{}"))
    print(_j.dumps({k: rep[k] for k in ("n", "finished", "wall_s", "turns", "turn_p50", "turn_p95", "turn_max",
                                        "interference", "max_lock_wait_s", "statuses")}, indent=1))
    return 0 if rep["finished"] == rep["n"] and not any(rep["interference"].values()) else 1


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
    f = ls.add_parser("fuzz", help="run the development fuzz set of supplier replies")
    f.add_argument("--cases", default="tests/agent/fuzz/replies.json")
    f.add_argument("--out", required=True)
    f.add_argument("--limit", type=int)
    f.add_argument("--cats")
    f.add_argument("--settings", help="JSON of live settings, e.g. {\"inbound_screen\": false}")
    f.set_defaults(func=_fuzz)
    ld = ls.add_parser("load", help="run N sessions at once and report interference and latency")
    ld.add_argument("--n", type=int, default=5)
    ld.add_argument("--root", required=True)
    ld.add_argument("--out", required=True)
    ld.add_argument("--request")
    ld.add_argument("--timeout", type=float, default=600)
    ld.add_argument("--settings", help="JSON merged into the request's settings")
    ld.set_defaults(func=_load)
    x = ls.add_parser("reset", help="remove session folders and owner.db under a live root")
    x.add_argument("--root")
    x.add_argument("--yes", action="store_true", help="skip the confirmation")
    x.set_defaults(func=_reset)
    s = ls.add_parser("stop", help="ask a running session to stop")
    s.add_argument("run_id")
    s.add_argument("--root")
    s.set_defaults(func=_stop)
