"""The WhatsApp bridge, receiving side: `/wa/webhook` on the console server (DECISIONS 2026-12-15 20:45, world's design).

Off unless MOLBHAV_WA_ENABLED=1 and `WhatsAppCloud.from_env()` returns a configured transport; otherwise every call here
answers as if the route did not exist. world's bridge sends; this side only receives:

    GET  /wa/webhook   Meta's handshake: WhatsAppCloud.verify(params)
    POST /wa/webhook   WhatsAppCloud.handle_webhook(raw body, X-Hub-Signature-256), both untouched

Each supplier message goes to ONE live run: the one world's bridge last wrote to that supplier in
(`<MOLBHAV_LIVE_DIR>/wa-routes.json`), else the newest going run whose request lists the supplier, else nowhere (logged,
never put into an old run). Text goes the phone page's way (console.say_as_supplier); a photo, voice note or PDF goes
through console.save_upload, so it gets the same checks as an upload from the phone page. Nothing here sends a message.
"""
from __future__ import annotations

import json
import os
import threading
from datetime import UTC, datetime
from pathlib import Path

ROUTES = "wa-routes.json"
ENDED = ("done", "stopped", "error", "cancelled")  # a session in any other state still takes supplier replies
MAX_BODY = 256 * 1024  # a webhook is JSON; media are fetched by id, never inline

_lock = threading.Lock()
_state: dict = {"cloud": None, "loaded": False}
log: list[dict] = []  # what was dropped or refused, and why (no numbers, no tokens)


def enabled() -> bool:
    return os.environ.get("MOLBHAV_WA_ENABLED") == "1"


def cloud():
    """The one receiving transport, or None when the bridge is off or not fully configured."""
    if not enabled():
        return None
    with _lock:
        if not _state["loaded"]:
            from molbhav.world.transport.whatsapp import WhatsAppCloud

            try:
                _state["cloud"] = WhatsAppCloud.from_env()
            except (OSError, ValueError, KeyError):  # a missing or broken directory file: the bridge stays off
                _state["cloud"] = None
            _state["loaded"] = True
        return _state["cloud"]


def use(transport) -> None:
    """Tests: put a transport in place (a WhatsAppCloud on MockWhatsApp's client), or None to read the env again."""
    with _lock:
        _state["cloud"], _state["loaded"] = transport, transport is not None
    log.clear()


def status() -> dict:
    """For the console's line: on or off, whether the local phones panel is set up; never a number, token or name."""
    from molbhav.ui import wa_admin

    on = cloud() is not None
    # supplier slots a phone answers on WhatsApp (ids only, as in the request): the stage tags those suppliers
    return {"on": on, "admin": wa_admin.available(), "slots": mapped() if on else []}


def verify(params: dict) -> tuple[int, str]:
    t = cloud()
    if t is None:
        return 404, "not found"
    return t.verify({k: (v[0] if isinstance(v, list) else v) for k, v in params.items()})


def _session_status(run_id: str) -> str | None:
    from molbhav.ui import console

    c = console._connect_live(run_id)
    if c is None:
        return None
    try:
        row = c.execute("select status from sessions limit 1").fetchone()
        return row[0] if row else None
    except Exception:  # noqa: BLE001 - a session still starting has no table yet
        return "starting"
    finally:
        c.close()


def _usable(run_id: str) -> bool:
    from molbhav.ui import console

    st = _session_status(run_id) if run_id else None
    return bool(run_id) and st is not None and st not in ENDED and console.read_only(run_id) is None


def route(supplier_id: str) -> str | None:
    """The live run this supplier's WhatsApp message belongs to, or None."""
    from molbhav.ui import console

    root = console.live_root()
    try:
        routes = json.loads((root / ROUTES).read_text())
    except (OSError, ValueError):
        routes = {}
    r = (routes.get(supplier_id) or {}).get("run_id") if isinstance(routes, dict) else None
    if r and _usable(r):
        return r
    for d in sorted(root.glob("live-*"), reverse=True) if root.is_dir() else []:  # run ids sort by start time
        try:
            req = json.loads((d / "request.json").read_text())
        except (OSError, ValueError):
            continue
        if supplier_id in (req.get("suppliers") or {}) and _usable(d.name):
            return d.name
        if _usable(d.name) and supplier_id in _added(d.name):  # added mid-run by the owner (add_supplier)
            return d.name
    return None


def _added(run_id: str) -> set[str]:
    """Suppliers the owner added to a run after it started; read-only, so a worker that is starting is never locked."""
    import sqlite3

    from molbhav.ui import console

    db = console.live_db(run_id)
    if db is None:
        return set()
    try:
        c = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=2)
        try:
            return {r[0] for r in c.execute("select supplier_id from events where kind='supplier_added'")}
        finally:
            c.close()
    except sqlite3.Error:
        return set()


def open_run() -> str | None:
    """The newest live run that still takes supplier replies, or None."""
    from molbhav.ui import console

    root = console.live_root()
    for d in sorted(root.glob("live-*"), reverse=True) if root.is_dir() else []:
        if (d / "request.json").exists() and _usable(d.name):
            return d.name
    return None


def mapped() -> list[str]:
    """Supplier slots with a phone in the directory (the bridge's own copy, re-read if the panel changed it)."""
    t = cloud()
    if t is None:
        return []
    if hasattr(t, "refresh"):
        t.refresh()
    return sorted(t.directory)


def as_human(request: dict) -> dict:
    """coord 15 Dec: a run started while phones are mapped takes those slots as people (added if missing), so a
    phone's reply reaches a thread a person plays. Untouched when the bridge is off or the request names no suppliers."""
    sup = request.get("suppliers")
    slots = mapped() if isinstance(sup, dict) else []
    if not slots:
        return request
    return request | {"suppliers": {**sup, **{s: "human" for s in slots}}}


def _deliver(m, t) -> str:
    """Queue one InboundMessage in its run; returns what happened (for the log and the test)."""
    from molbhav.ui import console

    run = route(m.supplier_id)
    if run is None:
        log.append({"event": "dropped", "supplier": m.supplier_id, "why": "no going session for this supplier"})
        return "dropped"
    if m.kind == "text":
        console.say_as_supplier(run, m.supplier_id, m.raw_text or "")
        return "text"
    path = Path(m.raw_path or "")
    try:
        payload = path.read_bytes()
        console.save_upload(run, m.supplier_id, m.kind, path.name, payload, m.raw_text or "")
        return m.kind
    except (OSError, ValueError) as exc:  # UploadRefused is a ValueError: the agent gets a line it can ask about
        why = str(exc) or type(exc).__name__
        log.append({"event": "refused", "supplier": m.supplier_id, "kind": m.kind, "why": why})
        console.say_as_supplier(run, m.supplier_id, f"[{m.kind} could not be used: {why}]")
        return "refused"
    finally:
        media = Path(getattr(t, "media_dir", "") or "")
        if m.raw_path and media.parts and path.resolve().is_relative_to(media.resolve()):
            path.unlink(missing_ok=True)  # the run's uploads/ now holds its own copy


LAST_INBOUND = "wa-last-inbound.json"  # {supplier_id: ISO time of that slot's phone's latest message}


def _seen(m) -> None:
    """coord 2026-12-16: a phone's message opens WhatsApp's 24 h window even when no negotiation is going (the
    presenter's T-30 'hi' is dropped, not queued). Its time is kept per supplier slot, never a number, in
    <MOLBHAV_LIVE_DIR>/wa-last-inbound.json, for world's bridge to see that the window is already open."""
    from molbhav.ui import console

    p = console.live_root() / LAST_INBOUND
    try:
        cur = json.loads(p.read_text()) if p.exists() else {}
    except (OSError, ValueError):
        cur = {}
    ts = getattr(m, "ts", None) or datetime.now(UTC).isoformat(timespec="seconds")
    if m.supplier_id and ts >= str(cur.get(m.supplier_id, "")):
        cur[m.supplier_id] = ts
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(cur, indent=1))
        tmp.replace(p)


def receive(raw: bytes, signature: str) -> tuple[int, dict]:
    """One webhook POST: (HTTP status, JSON answer). A bad signature is 403; anything else is 200 so Meta does not
    redeliver a message we have already queued or deliberately dropped."""
    t = cloud()
    if t is None:
        return 404, {"ok": False}
    n = len(getattr(t, "log", []))
    msgs = t.handle_webhook(raw, signature or "")
    if any(e.get("event") == "bad_signature" for e in getattr(t, "log", [])[n:]):
        return 403, {"ok": False, "error": "bad signature"}
    for m in msgs:
        _seen(m)
    done = [_deliver(m, t) for m in msgs]
    return 200, {"ok": True, "queued": sum(d not in ("dropped",) for d in done), "dropped": done.count("dropped")}
