"""A guard to put in front of the console before any public link exists (FH11): it passes on only the supplier
side of ONE negotiation. That means the judge page, the supplier chat, its uploads and its media. The owner's
console and every other API answer 404.

    uv run molbhav ui public --run <run_id> --upstream 8765 --port 8780

It prints a link with a fresh per-session token and the tunnel command that WOULD publish it. It never starts
a tunnel itself: exposing the laptop to the internet is the owner's decision.

Rules, all checked here before a byte goes upstream:
- token: `?t=<token>` on the first page sets an HttpOnly cookie; every request needs the cookie or the param;
- run: any `run` parameter must be the pinned run; media paths must lie under that run's own folder;
- rate: per client (the tunnel's CF-Connecting-IP, else the socket address) at most `rate` requests per 10 s,
  and at most `posts` messages or uploads per minute; over the limit answers 429 with Retry-After;
- size: uploads over the console's own limit are refused before they are read.
"""

from __future__ import annotations

import http.client
import secrets
import threading
import time
from collections import defaultdict, deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlencode, urlparse

PAGES = ("/judge", "/supplier", "/static/molbhav.css")
GETS = ("/api/supplier/thread", "/api/judge/personas", "/api/judge/breakit", "/media")
POSTS = ("/api/supplier/say", "/api/supplier/upload", "/api/judge/claim")
COOKIE = "molbhav_t"
MAX_BODY = 12 * 1024 * 1024


class Limiter:
    """Sliding windows per client: `rate` requests per 10 s, `posts` writes per 60 s."""

    def __init__(self, rate: int = 40, posts: int = 12):
        self.rate, self.posts = rate, posts
        self.hits: dict[tuple[str, str], deque] = defaultdict(deque)
        self.lock = threading.Lock()

    def allow(self, who: str, write: bool, now: float | None = None) -> float:
        """0 when allowed, else seconds to wait."""
        now = time.monotonic() if now is None else now
        with self.lock:
            for kind, cap, win in (("all", self.rate, 10.0), ("post", self.posts, 60.0)):
                if kind == "post" and not write:
                    continue
                q = self.hits[(who, kind)]
                while q and now - q[0] > win:
                    q.popleft()
                if len(q) >= cap:
                    return round(win - (now - q[0]), 1)
            self.hits[(who, "all")].append(now)
            if write:
                self.hits[(who, "post")].append(now)
            return 0.0


def make_guard(run: str, token: str, upstream: tuple[str, int], limiter: Limiter | None = None):
    lim = limiter or Limiter()

    class G(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):  # no request log: query strings carry the token
            pass

        def _deny(self, code: int, text: str, retry: float | None = None):
            body = text.encode()
            self.send_response(code)
            self.send_header("content-type", "text/plain; charset=utf-8")
            if retry:
                self.send_header("retry-after", str(int(retry) + 1))
            self.end_headers()
            self.wfile.write(body)

        def _who(self) -> str:
            return self.headers.get("CF-Connecting-IP") or self.client_address[0]

        def _token_ok(self, q: dict) -> bool:
            if secrets.compare_digest(q.get("t", [""])[0], token):
                return True
            for part in (self.headers.get("Cookie") or "").split(";"):
                k, _, v = part.strip().partition("=")
                if k == COOKIE and secrets.compare_digest(v, token):
                    return True
            return False

        def _check(self, write: bool):
            u = urlparse(self.path)
            q = parse_qs(u.query)
            allowed = POSTS if write else PAGES + GETS
            if u.path not in allowed:
                return self._deny(404, "not here")
            if not self._token_ok(q):
                return self._deny(403, "this link needs its code: scan the QR again")
            wait = lim.allow(self._who(), write)
            if wait:
                return self._deny(429, "slow down a little", wait)
            if "run" in q and q["run"] != [run]:
                return self._deny(403, "this link is for another negotiation")
            if u.path == "/media" and f"/{run}/" not in q.get("path", [""])[0]:
                return self._deny(403, "not part of this negotiation")
            q.pop("t", None)  # the token stops here
            return u.path + ("?" + urlencode(q, doseq=True) if q else "")

        def _forward(self, method: str, path: str, body: bytes | None):
            c = http.client.HTTPConnection(*upstream, timeout=60)
            hdrs = {k: v for k, v in self.headers.items() if k.lower() in ("content-type", "content-length", "range")}
            c.request(method, path, body=body, headers=hdrs)
            r = c.getresponse()
            data = r.read()
            self.send_response(r.status)
            for k, v in r.getheaders():
                if k.lower() in ("content-type", "cache-control", "retry-after", "accept-ranges", "content-range"):
                    self.send_header(k, v)
            q = parse_qs(urlparse(self.path).query)
            if "t" in q:  # the first page: keep the code in a cookie so the page's own calls carry it
                self.send_header("set-cookie", f"{COOKIE}={token}; Path=/; HttpOnly; SameSite=Strict")
            self.send_header("x-content-type-options", "nosniff")
            self.send_header("referrer-policy", "no-referrer")
            self.end_headers()
            self.wfile.write(data)
            c.close()

        def do_GET(self):
            p = self._check(False)
            if p:
                self._forward("GET", p, None)

        def do_POST(self):
            p = self._check(True)
            if not p:
                return
            n = int(self.headers.get("content-length") or 0)
            if n > MAX_BODY:
                return self._deny(413, "file too large")
            self._forward("POST", p, self.rfile.read(n) if n else b"")

    return G


def serve(run: str, upstream_port: int, port: int, rate: int = 40, posts: int = 12) -> None:
    token = secrets.token_urlsafe(16)
    srv = ThreadingHTTPServer(("127.0.0.1", port), make_guard(run, token, ("127.0.0.1", upstream_port),
                                                              Limiter(rate, posts)))
    local = f"http://127.0.0.1:{port}/judge?run={run}&t={token}"
    print(f"guard for {run}: only the judge and supplier pages pass, everything else is 404")
    print(f"local link (try it first): {local}")
    print("to publish it, the user would run (NOT run by this script):")
    print(f"  cloudflared tunnel --url http://127.0.0.1:{port}")
    print("then share https://<the-name-cloudflared-prints>/judge?run=" + run + "&t=<the token above>", flush=True)
    srv.serve_forever()
