"""FA57: typed events for an upstream outage, one episode per service, so the console's degraded screens are data.

  upstream_degraded {run_id (the session: a basket child), service: sie_local|serverless|anthropic, kind: timeout|rate_limited|unavailable|error, since, last_try_at,
                     attempts, retrying, model, affects: [step], fallback: {step: key}, waiting_threads: [{thread_id, supplier_id}],
                     update: bool (same episode, the waiting list or affects changed), text}
  upstream_recovered {run_id, service, since, recovered_at, duration_s, waiting_threads, degraded_event_id}

Steps: read, intent, guard, match, model. Fallback keys (fixed, worded by the console): read -> ask_to_type, intent -> rules,
guard -> rules, match -> ask_which_item, model -> backup_model. Nothing here changes a decision: the wrappers in `agent.fault`
already make a degraded step ask or hold, and a turn whose model read fell back is marked rate-unconfirmed by the session.
"""

from __future__ import annotations

import threading
from datetime import UTC, datetime

MAP = {  # notice code -> (service, step)
    "read_down": ("serverless", "read"),
    "intent_down": ("serverless", "intent"),
    "guard_down": ("serverless", "guard"),
    "match_down": ("sie_local", "match"),
    "api_fallback": ("anthropic", "model"),
}
FALLBACK = {"read": "ask_to_type", "intent": "rules", "guard": "rules", "match": "ask_which_item", "model": "backup_model"}
MODEL = {"serverless": "SIE Serverless", "sie_local": "local SIE", "anthropic": "Anthropic API"}


def kind_of(detail: str) -> str:
    d = (detail or "").lower()
    if "429" in d or "rate limit" in d or "rate_limit" in d or "too many" in d:
        return "rate_limited"
    if "timeout" in d or "timed out" in d or "readtimeout" in d:
        return "timeout"
    if any(x in d for x in ("not loaded", "not resident", "503", "502", "500", "unavailable", "connection", "refused", "faultinjected", "overloaded", "down")):
        return "unavailable"
    return "error"


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Upstream:
    def __init__(self, store, waiting, text_for=None, run_id=""):
        self.run_id = run_id
        self.store, self._waiting, self._text_for = store, waiting, text_for or (lambda code: "")
        self.open: dict[str, dict] = {}
        self.log: list[tuple[float, str, str]] = []  # (monotonic-ish time, service, step): what fell back, for marking turns
        self.lock = threading.Lock()

    def _body(self, ep: dict, update: bool) -> dict:
        return {"service": ep["service"], "kind": ep["kind"], "since": ep["since"], "last_try_at": ep["last_try_at"],
                "attempts": ep["attempts"], "retrying": True, "model": MODEL.get(ep["service"]),
                "affects": sorted(ep["affects"]), "fallback": {s: FALLBACK[s] for s in sorted(ep["affects"])},
                "waiting_threads": list(ep["waiting"]), "update": update,
                "drafting": "template_only" if "guard" in ep["affects"] else None, "run_id": self.run_id, "text": ep["text"]}

    def degraded(self, code: str, detail: str = "") -> None:
        if code not in MAP:
            return
        service, step = MAP[code]
        if code in ("guard_down", "intent_down") and ("classifier not loaded" in (detail or "") or "no answer" in (detail or "")):
            service = "sie_local"  # the local classifier is not resident (cold container, evicted): the local SIE, not Serverless
        import time

        with self.lock:
            self.log.append((time.time(), service, step))
            self.log = self.log[-200:]
            waiting = self._waiting()
            ep = self.open.get(service)
            if ep is None:
                ep = {"service": service, "kind": kind_of(detail), "since": _now(), "last_try_at": _now(), "attempts": 1,
                      "affects": {step}, "waiting": waiting, "text": self._text_for(code), "t0": time.time()}
                self.open[service] = ep
                ep["event_id"] = self.store.emit("upstream_degraded", "", "", service, self._body(ep, False))
                return
            ep["attempts"] += 1
            ep["last_try_at"] = _now()
            before = (sorted(ep["affects"]), ep["waiting"])
            ep["affects"].add(step)
            ep["waiting"] = [w for w in waiting if w not in ep["waiting"]] + ep["waiting"]
            if (sorted(ep["affects"]), ep["waiting"]) != before:  # one open episode per service: only a change is said again
                self.store.emit("upstream_degraded", "", "", service, self._body(ep, True))

    def ok(self, step: str) -> None:
        """A call of this step succeeded: the episode ends when none of its steps is still failing."""
        import time

        with self.lock:
            for service, ep in list(self.open.items()):
                if step in ep["affects"]:
                    ep["affects"].discard(step)
                    if not ep["affects"]:
                        del self.open[service]
                        self.store.emit("upstream_recovered", "", "", service, {
                            "service": service, "since": ep["since"], "recovered_at": _now(),
                            "duration_s": round(time.time() - ep["t0"], 1), "waiting_threads": ep["waiting"],
                            "degraded_event_id": ep.get("event_id"), "run_id": self.run_id})

    def guard_down(self) -> bool:
        """True while a guard episode is open: our wording is template-only meanwhile (rules-only screening is weaker on free text)."""
        with self.lock:
            return any("guard" in ep["affects"] for ep in self.open.values())

    def mark(self, service: str, step: str) -> None:
        """A turn used a backup path that raised nothing (a photo read by the backup OCR): marked like a fallback, no episode."""
        import time

        with self.lock:
            self.log.append((time.time(), service, step))

    def marks_since(self, t0: float) -> list[dict]:
        """What fell back during a turn that started at t0: [{service, step, fell_back_to}]."""
        with self.lock:
            seen, out = set(), []
            for ts, service, step in self.log:
                if ts >= t0 and (service, step) not in seen:
                    seen.add((service, step))
                    out.append({"service": service, "step": step, "fell_back_to": FALLBACK[step]})
            return out
