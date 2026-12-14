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


def live_env(run_id: str, local: bool = False) -> None:
    """The live worker's SIE setup: live mode, Serverless for heavy reads, light set warmed."""
    import os

    _load_env(Path(__file__).resolve().parents[4])
    os.environ["MOLBHAV_SIE_MODE"] = "live"
    os.environ.setdefault("SIE_STOP_USD", "10")
    if local:
        os.environ["SIE_SERVERLESS"] = "off"
    from molbhav.sie import live as sie_live

    sie_live.start(run_id=run_id, background=False)


def live_read_mode(request: dict) -> bool:
    """A session with a human supplier (a judge or the owner replying through the console) reads what they upload: a photo, voice note
    or PDF written under the live folder has no cached read, so strict mode (cache only, used by eval and the pinned runs, whose suppliers
    are simulated) is lifted for this worker. Returns True when it was lifted. A request with only simulated suppliers keeps it."""
    import os

    sup = request.get("suppliers") or {}
    human = any(v == "human" for v in sup.values()) or any((it or {}).get("suppliers") == "human" for it in (request.get("items") or []))
    if human and os.environ.get("MOLBHAV_READ_STRICT") == "1":
        os.environ.pop("MOLBHAV_READ_STRICT")
        return True
    return False


def main(argv: list[str] | None = None) -> int:
    from molbhav.agent.live.session import LiveSession

    _load_env(Path(__file__).resolve().parents[4])
    import os

    # live mode: heavy reads on Serverless, the light set resident, no restarts (sie's client)
    os.environ["MOLBHAV_SIE_MODE"] = "live"
    os.environ.setdefault("SIE_STOP_USD", "10")

    args = [a for a in (argv or sys.argv[1:]) if not a.startswith("--")]
    resume = "--resume" in (argv or sys.argv[1:])
    d = Path(args[0])
    (d / "worker.pid").write_text(str(os.getpid()))
    request = json.loads((d / "request.json").read_text())
    live_read_mode(request)
    if (request.get("settings") or {}).get("sie_local"):
        os.environ["SIE_SERVERLESS"] = "off"  # the request says local
    from molbhav.sie import live as sie_live

    stub = (request.get("settings") or {}).get("engine") == "stub"  # no SIE: nothing to warm
    try:
        if stub:
            raise RuntimeError("stub engine: no SIE warm-up")
        from molbhav.store import Store

        st = Store(d / "run.db", d.name, live=True)
        st.set_session(phase="warming models")  # the console shows it; the first turn waits for it
        st.close()
        sie_live.start(run_id=d.name, background=False)  # warm the light set, register the session
    except Exception as exc:  # noqa: BLE001  # a session still runs without the warm-up
        if not stub:
            (d / "worker.log").open("a").write(f"sie live.start failed: {exc}\n")
    try:
        if (request.get("settings") or {}).get("basket") and len(request.get("items") or []) >= 2:
            from molbhav.agent.live.basket import BasketSession

            bs = BasketSession(d, request)
            status = bs.resume() if resume and bs.resumable() else bs.run()
        else:
            sess = LiveSession(d, request)
            status = sess.resume() if resume and sess.resumable() else sess.run()
    finally:
        if not stub:
            sie_live.stop(d.name)
    return 0 if status in ("done", "stopped") else 1


if __name__ == "__main__":
    raise SystemExit(main())
