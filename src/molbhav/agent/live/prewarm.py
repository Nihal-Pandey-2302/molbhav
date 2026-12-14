"""Agent-side pre-warm: one throwaway drafted turn, so the model backend, its connection and the prompt cache are warm before
a judge's first message. Called by `molbhav.sie.prewarm` behind MOLBHAV_PREWARM; never on a stub engine; never in a session.

Cost: one `wording` call of the live prompt (WORDING_SYSTEM_LIVE plus a three-line user turn) and a reply of a greeting and a
closing. The tokens are the backend's own count, returned in the result and written to the spend ledger like any call; nothing
here is a typed number. Idempotent: it runs once per process.
"""

from __future__ import annotations

import threading
import time

_lock = threading.Lock()
_done: dict | None = None


def prewarm(settings: dict | None = None, run_id: str = "prewarm") -> dict:
    """Returns {"ok", "seconds", "tokens_in", "tokens_out", "skipped"}; never raises (a failed warm-up is not a failure)."""
    global _done
    with _lock:
        if _done is not None:
            return {**_done, "skipped": "already warmed"}
        from molbhav.agent.live import plan as planmod
        from molbhav.agent.live.settings import merge

        st = merge(settings or {})
        if st.get("engine") == "stub":
            return {"ok": False, "skipped": "stub engine", "seconds": 0.0, "tokens_in": 0, "tokens_out": 0}
        t0 = time.perf_counter()
        try:
            from molbhav.negotiate.draft import WORDING_SYSTEM_LIVE

            backend = planmod._backend(st, run_id)
            r = backend.complete(WORDING_SYSTEM_LIVE, [{"role": "user", "content": (
                "PURPOSE: accept\nLANGUAGE: hinglish\nFIX: none")}])
            out = {"ok": True, "seconds": round(time.perf_counter() - t0, 2), "tokens_in": getattr(r, "tokens_in", 0),
                   "tokens_out": getattr(r, "tokens_out", 0), "skipped": None}
        except Exception as exc:  # noqa: BLE001
            out = {"ok": False, "seconds": round(time.perf_counter() - t0, 2), "tokens_in": 0, "tokens_out": 0,
                   "skipped": f"{type(exc).__name__}: {exc}"[:160]}
        _done = out
        return out
