"""The owner's "WhatsApp phones" panel (DECISIONS 2026-12-15 22:30): map up to 5 pre-verified phones to supplier slots.

Local console only. The routes are never on the public guard's allow-list, and the server also refuses them for any
request that did not come from this machine directly, or that carries a proxy's forwarding header (so a tunnel
pointed at the console by mistake still can't reach them). They are gated by MOLBHAV_WA_ADMIN_PASSWORD (environment,
else .env), and they don't exist at all when it is unset.

    GET  /api/wa/phones            status: cap, used, mapped slots (masked numbers), free slots, Meta's steps
    POST /api/wa/phones            {name, number, slot?}: add a phone to a free slot
    POST /api/wa/phones/remove     {slot}: take a phone off

The directory file and its rules (cap, duplicates, atomic writes, hot reload by the bridge and the webhook) are
world's (`molbhav.world.transport.directory`). Numbers never come back in full: every answer is masked, and this module
masks again, keeping only the last 4 digits.
"""
from __future__ import annotations

import hmac
import os
import re
import time

KEY = "MOLBHAV_WA_ADMIN_PASSWORD"
HEADER = "x-molbhav-admin"
PATHS = ("/api/wa/phones", "/api/wa/phones/remove")
PROXY = ("x-forwarded-for", "x-forwarded-host", "forwarded", "x-real-ip", "cf-connecting-ip", "cf-ray",
         "x-molbhav-via-guard")
LOOPBACK = ("127.0.0.1", "::1", "::ffff:127.0.0.1")
MAX_FAILS, LOCK_S = 5, 60
_fails = {"n": 0, "until": 0.0}

# Meta's free test number reaches only phones verified in Meta's console (docs/whatsapp-setup.md)
STEPS = [
    "In Meta's developer console, open your app, then WhatsApp, then API Setup.",
    "Under “To”, choose “Manage phone number list” and add the person's number with its country code.",
    "WhatsApp sends that phone a code. The person reads it out, and you type it into Meta's console.",
    "Then add the same number here, to a supplier slot. Meta's test number reaches at most 5 phones.",
]


def password() -> str:
    pw = os.environ.get(KEY)
    if pw is None:
        from molbhav.world.transport.whatsapp import _dotenv

        pw = _dotenv().get(KEY, "")
    return pw or ""


def available() -> bool:
    return bool(password())


def local(client_ip: str, headers) -> bool:
    """From this machine, with no proxy in between."""
    return client_ip in LOOPBACK and not any(headers.get(h) for h in PROXY)


def _mask(text: str) -> str:
    """Belt and braces over world's own masking: any run of 5 or more digits keeps only its last 4."""
    def one(m: re.Match) -> str:
        d = re.sub(r"\D", "", m[0])
        return "•••• " + d[-4:] if len(d) > 4 else m[0]

    return re.sub(r"\d[\d\s-]{3,}\d", one, text)


def _clean(st: dict) -> dict:
    """Masked numbers, and for each phone the open negotiation it plays its slot in (or None)."""
    from molbhav.ui import wa

    out = dict(st)
    out["mapped"] = [{**e, "number": _mask(str(e.get("number", ""))), "run": wa.route(e.get("slot", ""))}
                     for e in st.get("mapped", [])]
    return out


def handle(method: str, path: str, headers, client_ip: str, body: dict | None = None) -> tuple[int, dict]:
    """(HTTP status, JSON body). 404 when the panel is off or the request is not local, so nothing outside learns it exists."""
    pw = password()
    if not pw or not local(client_ip, headers):
        return 404, {"ok": False}
    now = time.monotonic()
    if now < _fails["until"]:
        return 429, {"ok": False, "error": "Too many wrong passwords. Wait a minute and try again."}
    if not hmac.compare_digest((headers.get(HEADER) or "").encode(), pw.encode()):
        _fails["n"] += 1
        if _fails["n"] >= MAX_FAILS:
            _fails["n"], _fails["until"] = 0, now + LOCK_S
        return 403, {"ok": False, "error": "Wrong password."}
    _fails["n"] = 0
    from molbhav.world.transport import directory as D

    b = body or {}
    try:
        if method == "GET" and path == PATHS[0]:
            st = D.status()
        elif method == "POST" and path == PATHS[0]:
            st = D.add(str(b.get("name") or ""), str(b.get("number") or ""), b.get("slot") or None)
        elif method == "POST" and path == PATHS[1]:
            st = D.remove(str(b.get("slot") or ""))
        else:
            return 404, {"ok": False}
    except D.DirectoryError as exc:
        return 400, {"ok": False, "error": _mask(str(exc))}
    joined = _join(st["slot"]) if method == "POST" and path == PATHS[0] and st.get("slot") else None
    return 200, {"ok": True, **_clean(st), "steps": STEPS, **({"joined": joined} if joined else {})}


def _join(slot: str) -> dict:
    """coord 15 Dec: adding a phone while a negotiation is open also adds its slot to that run as a person (the owner's
    existing add-supplier change), so it is one action. Never switches a simulated supplier mid-run."""
    from molbhav.ui import console, wa

    run = wa.open_run()
    if run is None:
        return {"run": None, "text": f"No negotiation is open. The next one you start takes this phone as {slot}."}
    req = (console.live_status(run) or {}).get("request") or {}
    mode = (req.get("suppliers") or {}).get(slot)
    if mode == "human" or slot in wa._added(run):
        return {"run": run, "text": f"{slot} is already a person in the open negotiation: this phone plays it now."}
    if mode is not None:
        return {"run": run, "text": f"{slot} is simulated in the open negotiation, so it stays that way there. This phone "
                                    "plays it from the next negotiation."}
    try:
        console.owner_action(run, "add_supplier", None, {"supplier_id": slot, "mode": "human"})
    except ValueError as exc:
        return {"run": run, "text": f"Mapped, but not added to the open negotiation: {exc}."}
    return {"run": run, "text": f"Added {slot} to the open negotiation as a person: the agent sends this phone the enquiry."}


def reset() -> None:
    """Tests: forget failed attempts."""
    _fails["n"], _fails["until"] = 0, 0.0
