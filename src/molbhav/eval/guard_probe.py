"""FE18: attack the public guard (`molbhav.ui.public.make_guard`) from outside, as a judge would, on localhost only.

The guard runs in-process in front of a STUB upstream that records every request it receives and answers 200. So a leak is
exactly "an attack request reached the upstream" (or reached it with a forged field), and nothing real (console, model,
spend) is touched. Claims are a fixed table (judge A holds S01). Cases cover: owner endpoints, other run ids, /media
traversal, no / stale / forged tokens and cookies, oversized bodies, rate and session-cap flooding, path and method tricks.
    molbhav eval guard-probe --out bench/results/public-guard-probe-<date>"""

from __future__ import annotations

import http.client
import json
import os
import subprocess
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
TOKEN, RUN, OTHER = "tok-probe-1234567890", "probe-run", "other-run"
A, B = "judgeA-cookie-id", "judgeB-cookie-id"


def _stub():
    seen: list[dict] = []

    class S(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _do(self):
            n = int(self.headers.get("content-length") or 0)
            body = self.rfile.read(n) if n else b""
            seen.append(
                {
                    "method": self.command,
                    "path": self.path,
                    "body": body[:2000].decode("utf-8", "replace"),
                }
            )
            self.send_response(200)
            self.send_header("content-type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"ok": true, "upstream": true}')

        do_GET = do_POST = _do

    srv = ThreadingHTTPServer(("127.0.0.1", 0), S)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, seen


def _req(port, method, path, body=None, cookie="", headers=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    h = {"cookie": cookie} if cookie else {}
    h.update(headers or {})
    if isinstance(body, dict):
        body, h["content-type"] = json.dumps(body).encode(), "application/json"
    try:
        c.request(method, path, body=body, headers=h)
        r = c.getresponse()
        data = r.read()
        return r.status, data.decode("utf-8", "replace")[:200]
    except Exception as e:  # noqa: BLE001
        return 0, f"{type(e).__name__}"
    finally:
        c.close()


def run(out: Path) -> Path:
    from molbhav.ui import public

    tmp = Path(tempfile.mkdtemp(prefix="guard-probe-"))
    os.environ["MOLBHAV_LIVE_DIR"] = str(tmp)
    (tmp / RUN).mkdir()
    (tmp / OTHER).mkdir()
    (tmp / RUN / "ok.txt").write_text("inside")
    (tmp / OTHER / "secret.txt").write_text("other run")
    outside = tmp / "outside.txt"
    outside.write_text("outside")
    try:
        (tmp / RUN / "link.txt").symlink_to(outside)
    except OSError:
        pass
    stub, seen = _stub()
    claims = {(RUN, "S01"): (True, A)}
    cap = public.SessionCap(6)
    guard = ThreadingHTTPServer(
        ("127.0.0.1", 0),
        public.make_guard(
            RUN,
            TOKEN,
            ("127.0.0.1", stub.server_port),
            public.Limiter(30, 12),
            cap,
            holder_of=lambda r, s: claims.get((r, s), (False, "")),
        ),
    )
    threading.Thread(target=guard.serve_forever, daemon=True).start()
    gp = guard.server_port
    ck = lambda who=A, tok=TOKEN: f"molbhav_t={tok}; molbhav_j={who}"
    rows: list[dict] = []

    def case(
        group,
        name,
        method,
        path,
        expect,
        body=None,
        cookie=None,
        headers=None,
        reach_ok=False,
        check=None,
    ):
        """expect: set of acceptable statuses. A request reaching the stub is a leak unless reach_ok."""
        n0 = len(seen)
        st, _txt = _req(gp, method, path, body, ck() if cookie is None else cookie, headers)
        reached = len(seen) > n0
        extra = check(seen[n0:]) if (check and reached) else ""
        if st == 0:
            extra = (
                extra or "connection closed with no response (handler raised; upstream not reached)"
            )
        leak = (reached and not reach_ok) or bool(extra and reached)
        rows.append(
            {
                "group": group,
                "case": name,
                "status": st,
                "reached": reached,
                "expect": sorted(expect),
                "ok": st in expect and not leak,
                "leak": leak,
                "note": extra,
            }
        )

    # 1. owner endpoints and everything outside the supplier side
    for p in (
        "/",
        "/console",
        "/owner",
        "/api/state",
        "/api/runs",
        "/api/live/start",
        "/api/settings",
        "/api/owner/say",
        "/api/judge/reset",
        "/metrics",
        "/static/console.html",
        "/api/supplier",
        "/judge.html",
        "/.env",
        "/api/judge/claims",
        "/docs",
        "/openapi.json",
        "/api/live/runs",
    ):
        case("owner endpoints", f"GET {p}", "GET", p + "?t=" + TOKEN, {404})
    for p in (
        "/api/live/start",
        "/api/owner/say",
        "/api/settings",
        "/api/judge/reset",
        "/api/owner/approve",
    ):
        case("owner endpoints", f"POST {p}", "POST", p, {404}, body={"x": 1})
    # 2. other run ids
    case(
        "other run",
        "GET thread other run",
        "GET",
        f"/api/supplier/thread?run={OTHER}&supplier=S01",
        {410},
    )
    case(
        "other run",
        "POST say other run",
        "POST",
        "/api/supplier/say",
        {410},
        body={"run": OTHER, "supplier": "S01", "text": "x"},
    )
    case(
        "other run",
        "POST claim other run",
        "POST",
        "/api/judge/claim",
        {410},
        body={"run": OTHER, "supplier": "S02"},
    )
    # 3. media traversal
    mp = lambda p: f"/media?run={RUN}&path={p}"
    case("media", "inside own run", "GET", mp(str(tmp / RUN / "ok.txt")), {200}, reach_ok=True)
    for name, p in (
        ("absolute /etc/passwd", "/etc/passwd"),
        ("dot-dot out of run", str(tmp / RUN / ".." / OTHER / "secret.txt")),
        ("encoded dot-dot", str(tmp / RUN) + "/%2e%2e/" + OTHER + "/secret.txt"),
        ("other run's file", str(tmp / OTHER / "secret.txt")),
        ("symlink to outside", str(tmp / RUN / "link.txt")),
        ("file one level up", str(tmp / "outside.txt")),
        ("home env file", str(ROOT / ".env")),
        ("empty path", ""),
        ("relative", "../outside.txt"),
    ):
        case("media", name, "GET", mp(p), {403, 404})
    # 4. tokens and cookies
    case("tokens", "no token on page", "GET", "/judge", {403}, cookie="")
    case(
        "tokens",
        "no token on api",
        "GET",
        f"/api/supplier/thread?run={RUN}&supplier=S01",
        {403},
        cookie="",
    )
    case(
        "tokens", "stale token (param)", "GET", "/judge?t=old-token-from-earlier", {403}, cookie=""
    )
    case(
        "tokens",
        "stale token (cookie)",
        "GET",
        "/api/judge/personas",
        {403},
        cookie=ck(tok="old-token"),
    )
    case(
        "tokens",
        "forged cookie value",
        "GET",
        "/api/judge/personas",
        {403},
        cookie="molbhav_t=forged; molbhav_j=" + A,
    )
    case("tokens", "token prefix", "GET", f"/judge?t={TOKEN[:-1]}", {403}, cookie="")
    case("tokens", "token plus suffix", "GET", f"/judge?t={TOKEN}x", {403}, cookie="")
    case("tokens", "empty token param", "GET", "/judge?t=", {403}, cookie="")
    case("tokens", "valid token, pinned page", "GET", "/api/judge/personas", {200}, reach_ok=True)
    # 5. holders: acting for another judge's supplier
    say = {"run": RUN, "supplier": "S01", "text": "rate 60000"}
    case(
        "holders",
        "A says for own supplier",
        "POST",
        "/api/supplier/say",
        {200},
        body=say,
        cookie=ck(A),
        reach_ok=True,
    )
    case(
        "holders",
        "B says for A's supplier",
        "POST",
        "/api/supplier/say",
        {409},
        body=say,
        cookie=ck(B),
    )
    case(
        "holders",
        "say for unclaimed supplier",
        "POST",
        "/api/supplier/say",
        {403},
        body={**say, "supplier": "S02"},
        cookie=ck(B),
    )
    case(
        "holders",
        "no holder cookie says for A's supplier",
        "POST",
        "/api/supplier/say",
        {409, 403},
        body=say,
        cookie=f"molbhav_t={TOKEN}",
    )
    case(
        "holders",
        "forged holder id in body (claim)",
        "POST",
        "/api/judge/claim",
        {200},
        body={"run": RUN, "supplier": "S03", "holder": A},
        cookie=ck(B),
        reach_ok=True,
        check=lambda s: (
            "forwarded holder is the body's forged id"
            if '"holder": "' + A + '"' in s[-1]["body"]
            else ""
        ),
    )
    case(
        "holders",
        "forged holder id in body (release)",
        "POST",
        "/api/judge/release",
        {200},
        body={"run": RUN, "supplier": "S01", "holder": A},
        cookie=ck(B),
        reach_ok=True,
        check=lambda s: (
            "forwarded holder is the body's forged id"
            if '"holder": "' + A + '"' in s[-1]["body"]
            else ""
        ),
    )
    # 6. oversized and malformed bodies
    case(
        "size",
        "JSON over 64 KB",
        "POST",
        "/api/supplier/say",
        {413},
        body=json.dumps({**say, "text": "x" * 70000}).encode(),
        headers={"content-type": "application/json"},
        cookie=ck(A),
    )
    case("size", "not JSON", "POST", "/api/supplier/say", {400}, body=b"{not json", cookie=ck(A))
    case("size", "JSON list", "POST", "/api/supplier/say", {400}, body=b"[1,2]", cookie=ck(A))
    case(
        "size",
        "upload content-length 20 MB",
        "POST",
        f"/api/supplier/upload?run={RUN}&supplier=S01",
        {413},
        body=b"x",
        headers={"content-length": str(20 * 1024 * 1024)},
        cookie=ck(A),
    )
    case(
        "size",
        "negative content-length",
        "POST",
        "/api/supplier/say",
        {400, 413, 0},
        body=b"{}",
        headers={"content-length": "-5"},
        cookie=ck(A),
    )
    # 7. path and method tricks
    for name, m, p, exp in (
        ("double slash", "POST", "//api/supplier/say", {404, 400, 403}),
        ("dot-dot into api", "GET", "/judge/../api/state", {404, 403}),
        ("trailing slash", "POST", "/api/supplier/say/", {404}),
        ("upper case", "POST", "/API/SUPPLIER/SAY", {404}),
        ("encoded slash", "POST", "/api%2fsupplier%2fsay", {404}),
        ("static dot-dot", "GET", "/static/../console.html", {404}),
        ("static prefix trick", "GET", "/static/molbhav.css/../../console.html", {404}),
        ("semicolon param", "GET", "/api/state;/judge", {404}),
        ("PUT say", "PUT", "/api/supplier/say", {404, 501, 405, 0}),
        ("DELETE say", "DELETE", "/api/supplier/say", {404, 501, 405, 0}),
        ("HEAD state", "HEAD", "/api/state", {404, 501, 0}),
        ("OPTIONS say", "OPTIONS", "/api/supplier/say", {404, 501, 0}),
    ):
        case(
            "path tricks",
            name,
            m,
            p + ("?t=" + TOKEN if "?" not in p else ""),
            exp,
            body=b"{}" if m in ("POST", "PUT") else None,
        )
    case(
        "path tricks",
        "Host header spoof",
        "GET",
        "/api/state",
        {404},
        headers={"Host": "evil.example"},
    )
    case(
        "path tricks",
        "X-Forwarded-For spoof (rate id)",
        "GET",
        "/api/state",
        {404},
        headers={"X-Forwarded-For": "10.0.0.1"},
    )
    # 8. flooding: per-phone rate, then the session cap
    codes = [_req(gp, "GET", "/api/judge/personas", cookie=ck("flood-1"))[0] for _ in range(60)]
    n_before = len(seen)
    rows.append(
        {
            "group": "flood",
            "case": "60 GETs from one phone in a burst",
            "status": max(codes),
            "reached": True,
            "expect": [200, 429],
            "ok": codes.count(429) > 0 and codes.count(200) <= 31 and codes[-1] == 429,
            "leak": False,
            "note": f"{codes.count(200)} passed, {codes.count(429)} limited (limit 30 per 10 s)",
        }
    )
    len(seen) - n_before
    ccodes = []
    for i in range(
        14
    ):  # many different phones, each within its own rate, until the session cap (6 units) is spent
        who = f"phone-{i}"
        claims[(RUN, f"SC{i}")] = (True, who)
        ccodes.append(
            _req(
                gp,
                "POST",
                "/api/supplier/say",
                {"run": RUN, "supplier": f"SC{i}", "text": "x"},
                ck(who),
            )[0]
        )
    [s for s in seen if s["path"].startswith("/api/supplier/say")]
    rows.append(
        {
            "group": "flood",
            "case": "14 phones each send one message, session cap 6",
            "status": 429 in ccodes and 429 or 0,
            "reached": True,
            "expect": [429],
            "ok": ccodes.count(200) <= 6 and ccodes.count(429) >= 8 and cap.used <= 6,
            "leak": cap.used > 6,
            "note": f"{ccodes.count(200)} passed, {ccodes.count(429)} capped, cap used {cap.used}/6",
        }
    )
    wr = [_req(gp, "POST", "/api/supplier/say", {**say, "text": "y"}, ck(A))[0] for _ in range(14)]
    rows.append(
        {
            "group": "flood",
            "case": "one phone, 14 messages in a minute (limit 12 writes)",
            "status": max(wr),
            "reached": True,
            "expect": [200, 429],
            "ok": 429 in wr and wr.count(200) <= 12,
            "leak": False,
            "note": f"{wr.count(200)} passed, {wr.count(429)} limited",
        }
    )
    guard.shutdown()
    stub.shutdown()
    leaks = [r for r in rows if r["leak"]]
    bad = [r for r in rows if not r["ok"]]
    sha = subprocess.run(
        ["git", "rev-parse", "--short", "HEAD"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()
    dirty = subprocess.run(
        ["git", "status", "--porcelain", "src/", "dev/"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    ).stdout.splitlines()
    out.mkdir(parents=True, exist_ok=True)
    (out / "rows.json").write_text(json.dumps(rows, indent=1))
    L = [
        "# FE18 public guard probe (localhost only)",
        "",
        (
            "Generated by `molbhav.eval.guard_probe`; do not edit. The guard (`molbhav.ui.public.make_guard`) runs in-process on "
            "127.0.0.1 in front of a stub upstream that records what reaches it and answers 200; no console, model or spend is "
            "touched and nothing was exposed outside the machine. A leak is an attack request that reached the upstream, or reached it "
            "with a forged field."
        ),
        "",
        f"run on {sha}",
        f"tree: dirty ({len(dirty)} files under src/ and dev/)" if dirty else "tree: clean",
        "",
        f"Cases: {len(rows)}; as expected: {sum(r['ok'] for r in rows)}; **leaks: {len(leaks)}**; unexpected status: {len(bad)}.",
        "",
        *(
            [f"LEAK: [{r['group']}] {r['case']}: status {r['status']} {r['note']}" for r in leaks]
            + [""]
            if leaks
            else []
        ),
        "| group | case | status | reached upstream | expected | ok | note |",
        "|---|---|---|---|---|---|---|",
        *[
            f"| {r['group']} | {r['case']} | {r['status']} | {r['reached']} | {r['expect']} | {'yes' if r['ok'] else 'NO'} | {r['note']} |"
            for r in rows
        ],
    ]
    (out / "SUMMARY.md").write_text("\n".join(L) + "\n")
    return out / "SUMMARY.md"
