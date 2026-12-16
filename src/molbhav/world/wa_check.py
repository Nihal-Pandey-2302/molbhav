"""Read-only WhatsApp wiring check: is the webhook subscription active and pointed at MOLBHAV_PUBLIC_URL, and is the
app subscribed to the WABA that owns our number? GET requests only. Prints PASS/FAIL lines; never an id, token, number or URL.

    uv run python -m molbhav.world.wa_check  # exits 0 when every check passes, 1 otherwise, 2 when not configured
"""
from __future__ import annotations

import os
import sys

import httpx

from molbhav.world.transport.whatsapp import GRAPH, _dotenv


def _env() -> dict:
    from molbhav.world.transport.whatsapp import ROOT

    extra = {}
    p = ROOT / ".env"
    if p.exists():  # MOLBHAV_PUBLIC_URL is not a MOLBHAV_WA_ key, so the transport's reader skips it
        for line in p.read_text().splitlines():
            k, _, v = line.partition("=")
            if k.strip() == "MOLBHAV_PUBLIC_URL":
                extra[k.strip()] = v.strip().strip("'\"")
    return {**_dotenv(), **extra, **{k: v for k, v in os.environ.items() if k.startswith("MOLBHAV_")}}


def _get(c: httpx.Client, ver: str, path: str, token: str, **params) -> dict:
    r = c.get(f"{GRAPH}/{ver}/{path}", params={"access_token": token, **params})
    r.raise_for_status()
    return r.json()


def check(env: dict | None = None, client: httpx.Client | None = None) -> list[tuple[bool, str]]:
    e = env if env is not None else _env()
    need = ("MOLBHAV_WA_ACCESS_TOKEN", "MOLBHAV_WA_PHONE_NUMBER_ID", "MOLBHAV_WA_APP_SECRET", "MOLBHAV_PUBLIC_URL")
    miss = [k for k in need if not e.get(k)]
    if miss:
        return [(False, "not configured: missing " + ", ".join(miss))]
    ver, tok = e.get("MOLBHAV_WA_API_VERSION", "v21.0"), e["MOLBHAV_WA_ACCESS_TOKEN"]
    out: list[tuple[bool, str]] = []
    c = client or httpx.Client(timeout=15.0)
    try:
        dbg = _get(c, ver, "debug_token", tok, input_token=tok).get("data", {})
        app_id = str(dbg.get("app_id") or "")
        out.append((bool(dbg.get("is_valid")) and bool(app_id), "access token valid and belongs to an app"))
        waba = str(e.get("MOLBHAV_WA_WABA_ID") or "")
        if not waba:  # discovery: works only for tokens that list their assets (a system-user token often does not)
            wabas = [t for g in dbg.get("granular_scopes", []) if g.get("scope") == "whatsapp_business_management"
                     for t in g.get("target_ids", [])]
            for w in wabas:
                nums = _get(c, ver, f"{w}/phone_numbers", tok, fields="id").get("data", [])
                if any(str(n.get("id")) == e["MOLBHAV_WA_PHONE_NUMBER_ID"] for n in nums):
                    waba = str(w)
                    out.append((True, "the sending number belongs to a WhatsApp account this token lists"))
                    break
            if not waba:
                out.append((False, "WhatsApp account not found: set MOLBHAV_WA_WABA_ID in .env"))
        else:
            nums = _get(c, ver, f"{waba}/phone_numbers", tok, fields="id").get("data", [])
            ok = any(str(n.get("id")) == e["MOLBHAV_WA_PHONE_NUMBER_ID"] for n in nums)
            out.append((ok, "the sending number belongs to the WhatsApp account in MOLBHAV_WA_WABA_ID"))
            if not ok:
                waba = ""
        if waba:
            subs = _get(c, ver, f"{waba}/subscribed_apps", tok).get("data", [])
            ids = {str(((s.get("whatsapp_business_api_data") or {}).get("id")) or s.get("id")) for s in subs}
            out.append((app_id in ids, "the app is subscribed to that WhatsApp account (subscribed_apps)"))
        app_tok = f"{app_id}|{e['MOLBHAV_WA_APP_SECRET']}"
        hooks = _get(c, ver, f"{app_id}/subscriptions", app_tok).get("data", [])
        mine = next((h for h in hooks if h.get("object") == "whatsapp_business_account"), None)
        want = e["MOLBHAV_PUBLIC_URL"].rstrip("/") + "/wa/webhook"
        out.append((bool(mine) and bool(mine.get("active", True)), "a webhook subscription for WhatsApp is active"))
        out.append((bool(mine) and str(mine.get("callback_url", "")).rstrip("/") == want,
                    "its callback URL is MOLBHAV_PUBLIC_URL + /wa/webhook"))
        out.append((bool(mine) and any(f.get("name") == "messages" for f in mine.get("fields", [])),
                    "it is subscribed to the messages field"))
    except (httpx.HTTPError, KeyError, ValueError) as exc:
        out.append((False, f"Meta lookup failed: {type(exc).__name__}"))
    return out


if __name__ == "__main__":
    res = check()
    for ok, what in res:
        print(("PASS  " if ok else "FAIL  ") + what)
    sys.exit(2 if res and res[0][1].startswith("not configured") else 0 if all(o for o, _ in res) else 1)
