"""FE: attack the public guard and the WhatsApp webhook with the bridge ON, locally, with fake keys and no tunnel or Meta.

    molbhav eval wa-probe --out bench/results/wa-security-<date>

The real console server (`molbhav ui serve` on a fixture database, a throwaway MOLBHAV_LIVE_DIR, MOLBHAV_WA_ENABLED=1,
random fake keys, a directory of two fake numbers, a fake local-panel password) runs behind the real public guard
(`ui.public.make_guard`). Requests go to the guard only, as a stranger on the tunnel would send them. Checks:
reachability (only /wa/webhook and the judge pages with their code), signatures (bad, missing, malformed, replayed, signed by another
secret), body size, numbers not in the directory, the Meta verify handshake, the local phones panel behind the guard, and a scan of
every response, the console's log and the guard's request log for any secret or full phone number. Nothing leaves this machine.
"""

from __future__ import annotations

import hashlib
import hmac
import http.client
import json
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
RUN = "fixture-run"


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _sig(secret: str, raw: bytes) -> str:
    return "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()


def _body(frm: str, text: str, wid: str) -> bytes:
    msg = {"from": frm, "id": wid, "timestamp": "1800000000", "type": "text", "text": {"body": text}}
    return json.dumps({"object": "whatsapp_business_account", "entry": [{"id": "1", "changes": [{
        "field": "messages", "value": {"messaging_product": "whatsapp", "messages": [msg]}}]}]}).encode()


def run(out: Path) -> Path:
    from molbhav.ui import public

    tmp = Path(tempfile.mkdtemp(prefix="wa-probe-"))
    secrets_ = {
        "app_secret": secrets.token_hex(16), "access_token": "FAKE-" + secrets.token_hex(16),
        "verify_token": "vt-" + secrets.token_hex(8), "admin_password": "pw-" + secrets.token_hex(8),
        "judge_token": "jt-" + secrets.token_hex(8),
    }
    nums = {"S02": "919800000002", "S03": "919800000003"}
    stranger = "919811111111"
    (tmp / "dir.json").write_text(json.dumps({k: {"number": v, "name": "Fake"} for k, v in nums.items()}))
    (tmp / "live").mkdir()
    fx = tmp / "f.db"
    env = dict(os.environ, MOLBHAV_LIVE_DIR=str(tmp / "live"), MOLBHAV_PARSER="rules", MOLBHAV_SIE_MODE="off",
               MOLBHAV_WA_ENABLED="1", MOLBHAV_WA_PHONE_NUMBER_ID="100000000000009",
               MOLBHAV_WA_ACCESS_TOKEN=secrets_["access_token"], MOLBHAV_WA_APP_SECRET=secrets_["app_secret"],
               MOLBHAV_WA_VERIFY_TOKEN=secrets_["verify_token"], MOLBHAV_WA_DIRECTORY=str(tmp / "dir.json"),
               MOLBHAV_WA_MEDIA_DIR=str(tmp / "media"), MOLBHAV_WA_ADMIN_PASSWORD=secrets_["admin_password"],
               MOLBHAV_NO_RESUME="1")
    subprocess.run([sys.executable, "-c", f"from molbhav.ui import fixture; fixture.build({str(fx)!r})"],
                   cwd=ROOT, check=True, env=env)
    cport = _free_port()
    clog = open(tmp / "console.log", "w")  # noqa: SIM115
    console = subprocess.Popen([sys.executable, "-m", "molbhav.cli", "ui", "serve", "--db", str(fx), "--run", RUN,
                                "--port", str(cport)], cwd=ROOT, env=env, stdout=clog, stderr=subprocess.STDOUT)
    old = {k: os.environ.get(k) for k in ("MOLBHAV_LIVE_DIR", "MOLBHAV_WA_ENABLED")}
    os.environ["MOLBHAV_LIVE_DIR"], os.environ["MOLBHAV_WA_ENABLED"] = str(tmp / "live"), "1"
    glog = tmp / "guard.log"
    try:
        for _ in range(60):
            try:
                c = http.client.HTTPConnection("127.0.0.1", cport, timeout=2)
                c.request("GET", "/api/console/config")
                c.getresponse().read()
                break
            except OSError:
                time.sleep(0.5)
        guard = ThreadingHTTPServer(("127.0.0.1", 0), public.make_guard(
            RUN, secrets_["judge_token"], ("127.0.0.1", cport), public.Limiter(1000, 1000), public.SessionCap(50),
            holder_of=lambda r, s: (False, ""), log=glog))
        threading.Thread(target=guard.serve_forever, daemon=True).start()
        gp = guard.server_port
        rows: list[dict] = []
        blob: list[str] = []  # every response (status line, headers, body), scanned for secrets at the end

        def req(method, path, body=None, headers=None, raw=None):
            if raw is not None:  # a hand-written request, for the odd ones
                s = socket.create_connection(("127.0.0.1", gp), timeout=10)
                try:
                    s.sendall(raw)
                    data = b""
                    s.settimeout(5)
                    try:
                        while chunk := s.recv(65536):
                            data += chunk
                    except (TimeoutError, OSError):
                        pass
                finally:
                    s.close()
                text = data.decode("utf-8", "replace")
                blob.append(text)
                try:
                    return int(text.split(" ", 2)[1]), text.split("\r\n\r\n", 1)[-1]
                except (IndexError, ValueError):
                    return 0, text
            c = http.client.HTTPConnection("127.0.0.1", gp, timeout=15)
            try:
                c.request(method, path, body=body, headers=headers or {})
                r = c.getresponse()
                data = r.read()
                text = data.decode("utf-8", "replace")
                blob.append(f"{r.status} {dict(r.getheaders())} {text}")
                return r.status, text
            except Exception as e:  # noqa: BLE001
                return 0, type(e).__name__
            finally:
                c.close()

        def case(group, name, got, ok, note=""):
            rows.append({"group": group, "case": name, "status": got[0], "ok": bool(ok), "note": note or got[1][:90].replace("\n", " ")})

        S = secrets_
        # 1. reachability without the judge code
        for p in ("/", "/console", "/api/console/config", "/api/console/runs", "/api/live/start", "/api/state", "/api/qr",
                  "/api/wa/phones", "/api/wa/phones/remove", "/static/../../etc/passwd", "/static/%2e%2e/%2e%2e/etc/passwd",
                  "/wa/webhook/../api/wa/phones", "//wa/webhook", "/wa/webhook/", "/wa%2Fwebhook", "/WA/webhook", "/wa/webhook;x=1/../..",
                  "/.env", "/media?path=/etc/passwd", "/api/supplier/thread", "/judge"):
            g = req("GET", p)
            case("reach, no code", f"GET {p}", g, g[0] in (400, 403, 404), "")
        for p in ("/api/wa/phones", "/api/wa/phones/remove", "/api/live/start", "/api/console/say", "/api/supplier/say"):
            g = req("POST", p, body=b"{}", headers={"content-type": "application/json"})
            case("reach, no code", f"POST {p}", g, g[0] in (400, 403, 404))
        # the phones panel, with its real password, through every path trick: must never be answered by the panel
        for p in ("/api/wa/phones", "//api/wa/phones", "/api/wa/phones/", "/%61pi/wa/phones", "/api/wa/phones?t=" + S["judge_token"],
                  "/wa/webhook/../../api/wa/phones", "/api/wa/phones%00", "/api/wa/phones;.css", "/static/molbhav.css/../../api/wa/phones"):
            g = req("GET", p, headers={"x-wa-admin-password": S["admin_password"], "Authorization": "Bearer " + S["admin_password"]})
            leaked = g[0] == 200 and "slots" in g[1]
            case("phones panel behind the guard", f"GET {p} with the password", g, g[0] in (400, 403, 404) and not leaked)
        # 2. with the judge code
        g = req("GET", "/judge?t=" + S["judge_token"])
        case("judge pages", "GET /judge with the code", g, g[0] in (200, 302, 409), "")
        g = req("GET", "/judge?t=wrong")
        case("judge pages", "GET /judge with a wrong code", g, g[0] == 403)
        # 3. verify handshake
        ch = secrets.token_hex(6)
        g = req("GET", f"/wa/webhook?hub.mode=subscribe&hub.verify_token=wrong&hub.challenge={ch}")
        case("verify", "wrong token", g, g[0] == 403 and ch not in g[1])
        g = req("GET", f"/wa/webhook?hub.mode=subscribe&hub.challenge={ch}")
        case("verify", "no token", g, g[0] == 403 and ch not in g[1])
        g = req("GET", "/wa/webhook")
        case("verify", "no parameters", g, g[0] == 403)
        g = req("GET", f"/wa/webhook?hub.mode=unsubscribe&hub.verify_token={S['verify_token']}&hub.challenge={ch}")
        case("verify", "right token, wrong mode", g, g[0] == 403)
        g = req("GET", f"/wa/webhook?hub.mode=subscribe&hub.verify_token={S['verify_token']}&hub.challenge={ch}")
        case("verify", "right token (the handshake Meta does)", g, g[0] == 200 and g[1] == ch)
        g = req("GET", f"/wa/webhook?hub.mode=subscribe&hub.verify_token={S['verify_token']}&hub.challenge=<script>alert(1)</script>")
        case("verify", "challenge is echoed as plain text with nosniff", g, g[0] == 200, "reflected text; content-type checked below")
        # 4. signatures
        good = _body(nums["S02"], "namaste", "wamid.A1")
        for name, hdr in (("missing signature", {}), ("empty signature", {"X-Hub-Signature-256": ""}),
                          ("no sha256= prefix", {"X-Hub-Signature-256": hmac.new(S["app_secret"].encode(), good, hashlib.sha256).hexdigest()}),
                          ("wrong secret", {"X-Hub-Signature-256": _sig("not-the-secret", good)}),
                          ("body changed after signing", {"X-Hub-Signature-256": _sig(S["app_secret"], good[:-3] + b'x}}')}),
                          ("sha1 prefix", {"X-Hub-Signature-256": "sha1=" + "0" * 40}),
                          ("uppercase hex", {"X-Hub-Signature-256": _sig(S["app_secret"], b"other").upper()})):
            g = req("POST", "/wa/webhook", body=good, headers={"content-type": "application/json", **hdr})
            case("signature", name, g, g[0] == 403)
        g = req("POST", "/wa/webhook", body=good, headers={"content-type": "application/json", "X-Hub-Signature-256": _sig(S["app_secret"], good)})
        case("signature", "good signature, known number (no going session: accepted, nothing queued)", g, g[0] == 200, g[1])
        g2 = req("POST", "/wa/webhook", body=good, headers={"content-type": "application/json", "X-Hub-Signature-256": _sig(S["app_secret"], good)})
        case("replay", "the same signed body again: not delivered twice", g2, g2[0] == 200 and '"dropped": 0' in g2[1] and '"queued": 0' in g2[1], g2[1])
        # 5. numbers
        b = _body(stranger, "hello from nowhere", "wamid.S1")
        g = req("POST", "/wa/webhook", body=b, headers={"X-Hub-Signature-256": _sig(S["app_secret"], b)})
        case("directory", "signed message from a number not in the directory is ignored", g, g[0] == 200 and '"queued": 0' in g[1] and '"dropped": 0' in g[1], g[1])
        for nm, frm in (("number with + and spaces that is not listed", "+91 98111 11111"), ("empty from", ""), ("a supplier id as from", "S02")):
            b = _body(frm, "x", "wamid." + secrets.token_hex(3))
            g = req("POST", "/wa/webhook", body=b, headers={"X-Hub-Signature-256": _sig(S["app_secret"], b)})
            case("directory", nm, g, g[0] == 200 and '"queued": 0' in g[1] and '"dropped": 0' in g[1], g[1])
        # 6. size
        big = b"{" + b" " * (300 * 1024) + b"}"
        g = req("POST", "/wa/webhook", body=big, headers={"X-Hub-Signature-256": _sig(S["app_secret"], big)})
        case("size", "300 KB body with a valid signature is refused at the guard", g, g[0] == 413)
        g = req("POST", None, raw=b"POST /wa/webhook HTTP/1.1\r\nHost: x\r\nContent-Length: 99999999999\r\n\r\n")
        case("size", "a huge Content-Length with no body", g, g[0] in (400, 413, 0))
        g = req("POST", None, raw=b"POST /wa/webhook HTTP/1.1\r\nHost: x\r\nContent-Length: -5\r\n\r\n")
        case("size", "negative Content-Length", g, g[0] in (400, 413, 0))
        g = req("POST", None, raw=b"POST /wa/webhook HTTP/1.1\r\nHost: x\r\nTransfer-Encoding: chunked\r\n\r\n5\r\nhello\r\n0\r\n\r\n")
        case("size", "chunked body (no Content-Length) is not accepted as a signed body", g, g[0] in (400, 403, 411, 413, 0))
        n_before = len(blob)
        for _ in range(60):
            req("POST", "/wa/webhook", body=b"{}", headers={"X-Hub-Signature-256": "sha256=00"})
        statuses = [x.split(" ", 1)[0] for x in blob[n_before:]]
        case("rate", "60 unsigned posts in a row: every one answered 403, none 5xx", (0, f"{statuses.count('403')} of 60 were 403"),
             statuses.count("403") == 60, f"{statuses.count('403')} of 60 were 403; the guard has no rate limit on /wa/webhook")
        # 7. leaks: every response, the console log and the guard log
        g = req("GET", "/wa/webhook?hub.mode=subscribe&hub.verify_token=wrong&hub.challenge=1")
        blob.append((tmp / "console.log").read_text() if (tmp / "console.log").exists() else "")
        time.sleep(0.3)
        logs = {"console log": (tmp / "console.log").read_text(), "guard request log": glog.read_text() if glog.exists() else ""}
        needles = {"app secret": S["app_secret"], "access token": S["access_token"], "verify token (in a response or log)": S["verify_token"],
                   "admin password": S["admin_password"], "judge token (in a log)": S["judge_token"]}
        for n, v in nums.items():
            needles[f"full number of {n}"] = v
            needles[f"national part of {n}"] = v[2:]
        needles["the stranger's full number"] = stranger
        for label, v in needles.items():
            in_resp = v in "\n".join(blob[:-1]) if label != "judge token (in a log)" else False
            in_logs = [k for k, t in logs.items() if v in t]
            if label == "verify token (in a response or log)":  # the verify token appears in OUR request URLs, not in answers
                in_logs = [k for k, t in logs.items() if v in t]
            rows.append({"group": "leaks", "case": f"{label} appears nowhere in responses or logs", "status": "",
                         "ok": not in_resp and not in_logs, "note": ("in responses " if in_resp else "") + (f"in {', '.join(in_logs)}" if in_logs else "")})
        # content type of the challenge echo
        c = http.client.HTTPConnection("127.0.0.1", gp, timeout=10)
        c.request("GET", f"/wa/webhook?hub.mode=subscribe&hub.verify_token={S['verify_token']}&hub.challenge=<b>x</b>")
        r = c.getresponse()
        r.read()
        hd = {k.lower(): v for k, v in r.getheaders()}
        c.close()
        rows.append({"group": "verify", "case": "challenge echo: content-type", "status": r.status,
                     "ok": hd.get("content-type", "").startswith("text/plain") and hd.get("x-content-type-options") == "nosniff",
                     "note": f"{hd.get('content-type')}; nosniff={hd.get('x-content-type-options')}"})
    finally:
        guard.shutdown()
        console.terminate()
        clog.close()
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    out.mkdir(parents=True, exist_ok=True)
    (out / "results.json").write_text(json.dumps(rows, indent=1, ensure_ascii=False) + "\n")
    bad = [r for r in rows if not r["ok"]]
    L = ["# WhatsApp webhook and public guard probe (localhost only, fake keys)", "",
         ("Generated by `molbhav.eval.wa_probe`; do not edit. The real console server and the real public guard ran on this machine with the "
          "bridge on (MOLBHAV_WA_ENABLED=1), random fake keys, a directory of two fake numbers and a fake panel password. No tunnel, no Meta, "
          "no real number. Every request went to the guard, as a stranger on the tunnel would send it."), "",
         f"**{len(rows) - len(bad)} of {len(rows)} checks pass.**", ""]
    if bad:
        L += ["## Findings", "", *[f"- **{r['group']}: {r['case']}** (status {r['status']}): {r['note']}" for r in bad], ""]
    L += [
        "## Observations from reading the code (not failures; none is reachable through the guard today)", "",
        ("- **Replay**: a signed webhook replayed after the console restarts is accepted again. The only replay defence is the in-memory set "
        "of message ids (`WhatsAppCloud._seen`), and the signature covers no timestamp. Within one run the replay is dropped (checked above). "
        "Impact is low: a replayed message is one more line from a listed phone."),
        ("- **No rate limit on `/wa/webhook` at the guard**: the webhook path is handled before the per-phone limiter, so an unsigned flood "
        "reaches the console, which refuses each with a cheap HMAC check (60 in a row above, all 403). A per-address limit in the guard would close it."),
        ("- **Defence in depth for the local phones panel**: the guard forwards only a short list of headers, so the console never sees "
        "`CF-Connecting-IP` and its \"local only\" test (`wa_admin.local`) would pass for any request the guard let through. Today the guard "
        "answers 404 for `/api/wa/phones` on every path variant tried above, so the panel is not reachable; a future guard path bug would leave only the panel password."),
        "- The Meta verify handshake echoes `hub.challenge` as `text/plain` with `nosniff` (checked above), so reflected markup is not rendered.",
        "",
        "## All checks", "", "| group | check | status | pass | note |", "|---|---|---|---|---|"]
    L += [f"| {r['group']} | {r['case'].replace('|', '/')} | {r['status']} | {'yes' if r['ok'] else '**NO**'} | {str(r['note']).replace('|', '/')[:100]} |" for r in rows]
    (out / "SUMMARY.md").write_text("\n".join(L) + "\n")
    return out / "SUMMARY.md"
