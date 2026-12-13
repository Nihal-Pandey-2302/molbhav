"""Booking of the local SIE container for jobs, and priority for live sessions.

    from molbhav.sie.book import book, checkpoint, live_start, live_end

    with book("eval latency-run demo1", role="eval"):        # one measurement job at a time
        for item in items:
            checkpoint()                                       # yields here while a live session is running
            run(item)

    live_start(run_id)    # the live worker, when it starts: measurements pause at their next checkpoint
    live_end(run_id)      # when it ends (also cleared on its own if the process dies)

`book` holds an exclusive lock on bench/.locks/sie-job.lock (override the folder with MOLBHAV_LOCK_DIR) and
writes who holds it to sie-job.json. A dead holder never blocks: the kernel drops a lock when its
process dies, and a leftover info file is ignored when its pid is gone. `checkpoint()` returns at once
unless a live session's flag exists (one file per run under sie-live/, valid while its pid is alive);
then it waits, printing a line every 30 s, until every flag is gone. A single short SIE call never uses any
of this and is never blocked by it. Command line:
    python -m molbhav.sie.book status
    python -m molbhav.sie.book run "what" [--role eval] -- <command ...>   # book around any command
"""

from __future__ import annotations

import contextlib
import fcntl
import json
import os
import subprocess
import sys
import time
from pathlib import Path


def lock_dir() -> Path:
    d = Path(os.environ.get("MOLBHAV_LOCK_DIR", "bench/.locks"))
    d.mkdir(parents=True, exist_ok=True)
    return d


def _alive(pid: int | None) -> bool:
    if not pid:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def holder() -> dict | None:
    """Who holds the job lock now, or None. A leftover info file whose pid is gone is ignored."""
    f = lock_dir() / "sie-job.json"
    if not f.exists():
        return None
    try:
        info = json.loads(f.read_text())
    except (OSError, json.JSONDecodeError):
        return None
    return info if _alive(info.get("pid")) else None


@contextlib.contextmanager
def book(what: str, role: str | None = None, timeout_s: float | None = None, quiet: bool = False):
    """Hold the SIE job lock for a measurement or batch; waits (logging every 30 s) if another job holds it."""
    path = lock_dir() / "sie-job.lock"
    with path.open("a") as f:
        t0, last = time.time(), 0.0
        while True:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if timeout_s is not None and time.time() - t0 > timeout_s:
                    raise TimeoutError(
                        f"SIE job lock still held after {timeout_s:.0f}s: {holder()}"
                    ) from None
                if not quiet and time.time() - last > 30:
                    h = holder() or {}
                    print(f"[sie-book] waiting for {h.get('role', '?')}: {h.get('what', '?')} "
                          f"(pid {h.get('pid')}), {time.time() - t0:.0f}s", flush=True)  # fmt: skip
                    last = time.time()
                time.sleep(2)
        info = {"pid": os.getpid(), "what": what, "role": role or os.environ.get("MOLBHAV_ROLE", "?"),
                "since": time.strftime("%Y-%m-%dT%H:%M:%S%z")}  # fmt: skip
        (lock_dir() / "sie-job.json").write_text(json.dumps(info))
        try:
            yield info
        finally:
            with contextlib.suppress(OSError):
                (lock_dir() / "sie-job.json").unlink()
            fcntl.flock(f, fcntl.LOCK_UN)


# -- live sessions have priority -----------------------------------------------------------------
def _live_dir() -> Path:
    d = lock_dir() / "sie-live"
    d.mkdir(parents=True, exist_ok=True)
    return d


_SELF: set[str] = set()  # live sessions started by this process


def is_live_process() -> bool:
    """This process registered a live session (`live_start`) and has not ended it: it is a live
    process, whatever MOLBHAV_SIE_MODE says (see `serverless.live_mode`)."""
    return bool(_SELF)


def live_start(run_id: str) -> None:
    """A live session starts: measurements yield before their next SIE call until `live_end`."""
    _SELF.add(run_id)
    (_live_dir() / f"{run_id}.json").write_text(json.dumps({"pid": os.getpid(), "run_id": run_id,
                                                            "since": time.strftime("%Y-%m-%dT%H:%M:%S%z")}))  # fmt: skip


def live_end(run_id: str) -> None:
    _SELF.discard(run_id)
    with contextlib.suppress(OSError):
        (_live_dir() / f"{run_id}.json").unlink()


def live_active() -> list[dict]:
    """Live sessions whose process is alive (a flag left by a dead process is deleted)."""
    out = []
    for f in _live_dir().glob("*.json"):
        try:
            info = json.loads(f.read_text())
        except (OSError, json.JSONDecodeError):
            continue
        if _alive(info.get("pid")):
            out.append(info)
        else:
            with contextlib.suppress(OSError):
                f.unlink()
    return out


def checkpoint(poll_s: float = 2.0, max_wait_s: float = 3600.0) -> float:
    """Call between the items of a long job: returns at once if no live session runs; otherwise waits
    until all have ended (or max_wait_s). Returns the seconds waited."""
    t0, last = time.time(), 0.0
    while live_active():
        if time.time() - t0 > max_wait_s:
            break
        if time.time() - last > 30:
            print(
                f"[sie-book] yielding to live session(s) {[a['run_id'] for a in live_active()]}",
                flush=True,
            )
            last = time.time()
        time.sleep(poll_s)
    return time.time() - t0


def booked(what: str, role: str = "sie"):
    """Decorator: run the function inside `book(what, role)`."""

    def deco(fn):
        import functools

        @functools.wraps(fn)
        def wrapper(*a, **k):
            with book(what, role):
                return fn(*a, **k)

        return wrapper

    return deco


def main(argv: list[str]) -> int:
    if argv[:1] == ["status"]:
        print("job holder:", holder() or "none")
        print("live sessions:", [a["run_id"] for a in live_active()] or "none")
        return 0
    if argv[:1] == ["run"] and "--" in argv:
        i = argv.index("--")
        what = argv[1] if len(argv) > 1 and argv[1] != "--" else "job"
        role = argv[argv.index("--role") + 1] if "--role" in argv else None
        with book(what, role):
            return subprocess.call(argv[i + 1 :])
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
