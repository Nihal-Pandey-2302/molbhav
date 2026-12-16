"""The guard in front of the console for the judges' public link (FH11, FH47). It passes on only the supplier side
of ONE negotiation: the judge page, the supplier chat, its uploads and its media. The owner's console and every
other API answer 404.

    uv run molbhav ui public --run <run_id> --upstream 8765 --port 8780    # one pinned run
    uv run molbhav ui public --follow --upstream 8765 --port 8780          # final day: whichever run is live

It never starts a tunnel: exposing the laptop is the user's decision. `demo/final_day.py --public` starts it and
prints the exact cloudflared command for the user to run.

Rules, all checked here before a byte goes upstream:
- token: `?t=<token>` on the first page sets an HttpOnly cookie; every request needs the cookie or the param. A
  token from an earlier guard (or past its lifetime) gets the "expired" state, a missing one "no_code";
- run: the pinned run (or, with --follow, the newest live run still negotiating); a `run` in the query or the JSON
  body must be that run. Media paths must resolve inside that run's own folder;
- judges: each phone gets its own id (cookie). A claim carries that id; a message or upload goes through only for
  the supplier this phone holds, so judges playing at once never write as each other's supplier;
- rate: per phone (its id, else the address) at most `rate` requests per 10 s and `posts` writes per minute;
- spend: one cap on supplier messages and uploads for the whole session, across all judges, sized from the
  measured cost per negotiation (`cap_from_cost`), kept on disk so a restart doesn't reset it;
- size: uploads over the console's own limit are refused before they are read.
A refusal is JSON with a `state` for the pages' own calls, and a designed phone page for a page load.
"""

from __future__ import annotations

import html
import http.client
import json
import math
import os
import re
import secrets
import threading
import time
from collections import defaultdict, deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse

from molbhav.ui import assets, wa

PAGES = ("/judge", "/supplier", "/static/molbhav.css")
GETS = ("/api/supplier/thread", "/api/judge/personas", "/api/judge/breakit", "/media")
POSTS = ("/api/supplier/say", "/api/supplier/upload", "/api/judge/claim", "/api/judge/release")
WA_HOOK = "/wa/webhook"  # the only path a request without the judges' code may reach, and only while the bridge is on
HOOK_PER_MIN = 30  # per address on WA_HOOK; Meta's real traffic for a 5-phone test number is far below it
VIA = "x-molbhav-via-guard"  # set on every forwarded request; the console refuses owner routes that carry it
READS = ("/api/supplier/thread",)  # per-supplier reads: served only to the phone holding that supplier (/media below)
WRITES = {"/api/supplier/say": 1, "/api/supplier/upload": 2}  # cap units: an upload may be read by the frontier
COOKIE, HOLDER = "molbhav_t", "molbhav_j"
MAX_BODY = 12 * 1024 * 1024
CSS = Path(__file__).parent / "static" / "molbhav.css"
REPO = Path(__file__).resolve().parents[3]
COST_SUMMARY = REPO / "bench/results/cost-per-negotiation-2026-12-14/SUMMARY.md"
CALLS_PER_POST = 3  # a supplier message costs at most: one frontier read when Gemma's is in doubt, one draft, one spare
BUDGET_USD = 10.0  # the most public use may spend on the frontier in one final session (coord can change it)


def cap_from_cost(budget_usd: float = BUDGET_USD, summary: Path = COST_SUMMARY) -> dict:
    """How many supplier messages the public link takes in one session, from eval's measured cost per negotiation:
    (max $ per negotiation / mean LLM calls per negotiation) = $ per call; x CALLS_PER_POST = $ per message;
    budget / that, rounded down. The max, not the mean, so a costly turn can't push past the budget."""
    text = summary.read_text()
    mx = float(re.search(r"max \$([0-9]+(?:\.[0-9]+)?)", text).group(1))
    calls = float(re.search(r"LLM calls per negotiation mean ([0-9]+(?:\.[0-9]+)?)", text).group(1))
    per_post = mx / calls * CALLS_PER_POST
    cap = math.floor(budget_usd / per_post)
    rel = summary.relative_to(REPO) if summary.is_relative_to(REPO) else summary
    return {"cap": cap, "per_post_usd": round(per_post, 4), "budget_usd": budget_usd, "source": str(rel),
            "trail": f"${mx:.3f} max per negotiation / {calls:g} LLM calls = ${mx / calls:.4f} per call; "
                     f"x {CALLS_PER_POST} calls per message = ${per_post:.4f}; ${budget_usd:g} / ${per_post:.4f} "
                     f"= {cap} messages (an upload counts 2)"}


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

    def window(self, who: str, kind: str, cap: int, win: float, now: float | None = None) -> float:
        """One sliding window of its own (`kind` keeps it apart from the judges' ones): 0 when allowed, else wait."""
        now = time.monotonic() if now is None else now
        with self.lock:
            q = self.hits[(who, kind)]
            while q and now - q[0] > win:
                q.popleft()
            if len(q) >= cap:
                return round(win - (now - q[0]), 1)
            q.append(now)
            return 0.0


class SessionCap:
    """One budget of supplier messages for the whole public session, shared by every judge. On disk when `path` is
    given (final day: in the day's live dir), so restarting the guard doesn't hand out a fresh budget."""

    def __init__(self, cap: int, path: Path | None = None):
        self.cap, self.path, self.lock = cap, path, threading.Lock()
        self.used = 0
        if path and path.exists():
            try:
                self.used = int(json.loads(path.read_text()).get("used", 0))
            except (ValueError, OSError):
                self.used = 0

    def take(self, n: int = 1) -> bool:
        with self.lock:
            if self.used + n > self.cap:
                return False
            self.used += n
            self._save()
            return True

    def give_back(self, n: int = 1) -> None:  # the message never reached the console (upstream down)
        with self.lock:
            self.used = max(0, self.used - n)
            self._save()

    def _save(self) -> None:
        if self.path:
            self.path.write_text(json.dumps({"used": self.used, "cap": self.cap}))


class Pin:
    """The run judges may reach: one fixed run, or (follow) the newest live run still negotiating, looked up at most
    every 2 s."""

    def __init__(self, run: str | None = None, follow=None):
        self.run, self.follow, self.at, self.lock = run, follow, -1e9, threading.Lock()

    def current(self) -> str | None:
        if not self.follow:
            return self.run
        with self.lock:
            if time.monotonic() - self.at > 2:
                self.run, self.at = self.follow(), time.monotonic()
            return self.run


# What a judge's phone shows when the guard says no: title, body, whether the page tries again by itself.
STATES = {
    "no_code": ("This link needs its code",
                "Open the link exactly as we shared it, or scan the QR code on the owner's screen again.", 0),
    "expired": ("This link has expired",
                "The owner has started a fresh link. Scan the QR code on the owner's screen again.", 0),
    "slow": ("One moment", "Too many taps in a short time. This page tries again in {retry} s.", 1),
    "cap": ("The demo is full for today",
            ("This public link takes {cap} supplier messages in all, so the demo's cost stays fixed, and they have "
            "all been used. The negotiation carries on: watch it on the owner's screen, or tell us in the call what "
            "you would say and we'll type it in for you."), 0),
    "upstream_down": ("Molbhav isn't answering",
                      ("The laptop running the demo didn't reply. This page tries again every 10 s; nothing you sent "
                      "is lost."), 1),
    "ended": ("This negotiation has ended",
              "The owner finished it or started a new one. Open the current one to play a supplier there.", 0),
    "waiting": ("No negotiation yet", "The owner hasn't started one. This page opens it as soon as they do.", 1),
}


def state_page(state: str, **facts) -> bytes:
    """A whole phone page, styles inline: the console (and its stylesheet) may be the thing that is down."""
    title, body, again = STATES[state]
    retry = int(facts.get("retry") or 10)
    css = (CSS.read_text() if CSS.exists() else "").replace('url("fonts/', 'url("/static/fonts/')  # inlined: fonts from the root
    act = ('<a class="btn primary" href="/judge">Open the current negotiation</a>' if state in ("ended",) else
           '<a class="btn secondary" href="">Try again now</a>' if again else "")
    tone = {"cap": "needs", "slow": "needs", "waiting": "needs", "upstream_down": "blocked"}.get(state, "blocked")
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
{f'<meta http-equiv="refresh" content="{retry if state == "slow" else 10}">' if again else ''}
<title>{html.escape(title)} · Molbhav</title><style>{css}
html,body{{min-height:100%}}body{{display:flex;justify-content:center;background:var(--sunk);margin:0}}
.phone{{width:100%;max-width:430px;min-height:100vh;min-height:100dvh;display:flex;flex-direction:column;background:var(--paper)}}
.top{{display:flex;align-items:center;gap:10px;padding:var(--s3) var(--s4);background:var(--surface);border-bottom:1px solid var(--line)}}
.top b{{font-weight:700;font-size:var(--t-m)}}.top span{{color:var(--ink-3);font-weight:500;font-size:var(--t-xs)}}
.top i{{width:32px;height:32px;border-radius:10px;background:var(--brand);color:var(--on-solid);display:grid;place-items:center;font:700 18px/1 var(--f);font-style:normal}}
.body{{flex:1;padding:var(--s5,24px) var(--s4);display:flex;flex-direction:column;gap:var(--s3)}}
.body h1{{font-size:var(--t-xl);line-height:1.15;margin:0}}.body p{{margin:0;font-size:var(--t-m);line-height:1.45}}
.body .btn{{width:100%;justify-content:center;min-height:52px;text-decoration:none;margin-top:var(--s2)}}
</style></head><body><main class="phone" data-state="{state}">
<header class="top"><i aria-hidden="true">म</i><b>Molbhav</b> <span lang="hi">मोल-भाव</span></header>
<section class="body" role="alert"><div class="banner {tone}" style="align-self:flex-start">{html.escape(_badge(state), quote=False)}</div>
<h1>{html.escape(title, quote=False)}</h1><p>{html.escape(body.format(retry=retry, cap=facts.get("cap", "")), quote=False)}</p>{act}</section>
</main></body></html>""".encode()


def _badge(state: str) -> str:
    return {"slow": "Busy", "cap": "Message limit reached", "upstream_down": "Not reachable", "waiting": "Waiting",
            "ended": "Finished", "expired": "Link expired", "no_code": "Link incomplete"}[state]


def _console():
    from molbhav.ui import console

    return console


def _in_run(path: str, run: str) -> bool:
    """A media path the run's own chat shows: it resolves (symlinks and ../ undone) inside the run's live folder."""
    c = _console()
    root = Path(os.path.realpath(c.live_root() / run))
    try:
        return Path(os.path.realpath(path)).is_relative_to(root)
    except (ValueError, OSError):
        return False


def make_guard(run: str | None, token: str, upstream: tuple[str, int], limiter: Limiter | None = None,
               cap: SessionCap | None = None, follow=None, expires_at: float | None = None, holder_of=None,
               log: Path | None = None):
    """`log`: one JSON line per request a judge's phone makes (time, method, path, status, state, a short phone id,
    the supplier, the run): never the query string or the cookie, which carry the code."""
    lim = limiter or Limiter()
    log_lock = threading.Lock()
    pin = Pin(run, follow)
    budget = cap or SessionCap(10**9)

    def whose(r: str, sup: str):
        return (holder_of or _console().judge_holder)(r, sup)

    def _media_mine(r: str, path: str, me: str) -> bool:
        """A media file only for the phone whose supplier's conversation shows it: the run's suppliers this phone
        holds, and the files their own threads carry (the upload folder is shared by every phone)."""
        c = _console()
        sups = ((c.live_status(r) or {}).get("request") or {}).get("suppliers") or {}
        mine = [s for s in sups if whose(r, s) == (True, me)]
        try:
            want = os.path.realpath(path)
        except (ValueError, OSError):
            return False
        for s in mine:
            for m in (c.supplier_thread(r, s) or {}).get("messages") or []:
                if m.get("raw_path") and os.path.realpath(m["raw_path"]) == want:
                    return True
        return False

    class G(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):  # no stock request log: query strings carry the token
            pass

        def _note(self, status: int, state: str = "") -> None:
            if not log:
                return
            u = urlparse(self.path)
            q = parse_qs(u.query)
            who = (self._cookies().get(HOLDER) or getattr(self, "new_holder", "") or "")[:6]
            line = {"t": time.strftime("%H:%M:%S"), "m": self.command, "path": u.path, "status": status,
                    "state": state, "phone": who,
                    "supplier": q.get("supplier", [""])[0] or getattr(self, "hint", {}).get("supplier", ""),
                    "persona": getattr(self, "hint", {}).get("persona", ""),
                    "run": (q.get("run") or [pin.run or ""])[0],
                    "via": "tunnel" if self.headers.get("CF-Connecting-IP") else "local"}
            with log_lock, log.open("a") as f:
                f.write(json.dumps(line) + "\n")

        def _cookies(self) -> dict:
            out = {}
            for part in (self.headers.get("Cookie") or "").split(";"):
                k, _, v = part.strip().partition("=")
                out[k] = v
            return out

        def _api(self) -> bool:
            return urlparse(self.path).path.startswith(("/api/", "/media", WA_HOOK))

        def _deny(self, code: int, state: str, text: str, retry: float | None = None, **facts):
            if self._api() or state in ("taken", "claim_first", "not_here", "too_big", "other_run", "no_run"):
                body = json.dumps({"ok": False, "state": state, "error": text,
                                   **({"retry_after": int(retry) + 1} if retry else {}), **facts}).encode()
                ctype = "application/json"
            else:
                body, ctype = state_page(state, retry=int(retry or 0) + 1 if retry else None, **facts), "text/html"
            self._note(code, state)
            self.send_response(code)
            self.send_header("content-type", ctype + "; charset=utf-8")
            self.send_header("cache-control", "no-store")
            if retry:
                self.send_header("retry-after", str(int(retry) + 1))
            self.end_headers()
            self.wfile.write(body)

        def _who(self) -> str:
            return self._cookies().get(HOLDER) or self.headers.get("CF-Connecting-IP") or self.client_address[0]

        def _token(self, q: dict) -> str:
            """'' when good, else the state: no_code (none given) or expired (an old guard's, or past its time)."""
            given = q.get("t", [""])[0] or self._cookies().get(COOKIE, "")
            if not given:
                return "no_code"
            if not secrets.compare_digest(given, token):
                return "expired"
            if expires_at and time.time() > expires_at:
                return "expired"
            return ""

        def _length(self) -> int | None:
            """The request's Content-Length, or None when it is missing-but-needed, negative or not a number."""
            try:
                n = int(self.headers.get("content-length") or 0)
            except ValueError:
                return None
            return n if n >= 0 else None

        def _check(self, write: bool):
            """(path to forward, JSON body to forward or None), or None after a refusal was sent."""
            if write and self._length() is None:  # eval FE18: a negative length used to drop the connection
                return self._deny(400, "not_here", "bad length")
            u = urlparse(self.path)
            q = parse_qs(u.query)
            if not write and assets.is_asset(u.path):  # the stylesheet and fonts carry nothing of the run
                return u.path, None
            if u.path == WA_HOOK:  # the WhatsApp bridge (DECISIONS 2026-12-15 20:45): Meta has no judge token; the
                # verify token (GET) and the HMAC signature (POST) are checked upstream. Nothing else is exempt.
                if not wa.enabled():
                    return self._deny(404, "not_here", "not here")
                addr = self.headers.get("CF-Connecting-IP") or self.client_address[0]  # no judge cookie here
                wait = lim.window(addr, "wa_hook", HOOK_PER_MIN, 60.0)
                if wait:
                    return self._deny(429, "slow", STATES["slow"][1].format(retry=int(wait) + 1), wait)
                if write and (self._length() or 0) > wa.MAX_BODY:
                    return self._deny(413, "too_big", "too large")
                return self.path, None
            if u.path not in (POSTS if write else PAGES + GETS):
                return self._deny(404, "not_here", "not here")
            bad = self._token(q)
            if bad:
                return self._deny(403, bad, STATES[bad][1])
            self.holder = self._cookies().get(HOLDER) or ""
            self.new_holder = "" if self.holder else secrets.token_urlsafe(12)
            wait = lim.allow(self._who(), write)
            if wait:
                return self._deny(429, "slow", STATES["slow"][1].format(retry=int(wait) + 1), wait)
            cur = pin.current()
            body = None
            if write and u.path != "/api/supplier/upload":
                n = self._length() or 0
                if n > 64 * 1024:
                    return self._deny(413, "too_big", "too large")
                try:
                    body = json.loads(self.rfile.read(n) or b"{}") if n else {}
                except json.JSONDecodeError:
                    return self._deny(400, "not_here", "not JSON")
                if not isinstance(body, dict):
                    return self._deny(400, "not_here", "not JSON")
                self.hint = {k: str(body.get(k) or "")[:12] for k in ("supplier", "persona")}
            asked = (body or {}).get("run") if body is not None else q.get("run", [None])[0]
            if cur is None:
                if u.path == "/judge" or u.path == "/api/judge/personas" or u.path == "/api/judge/breakit":
                    q.pop("run", None)  # the judge page waits, polling for the run to start
                elif write:
                    return self._deny(409, "no_run", "No negotiation is running yet: ask the owner to start one.")
                else:
                    return self._deny(409 if self._api() else 200, "waiting", STATES["waiting"][1])
            elif asked and asked != cur:
                if u.path == "/judge" and follow:  # an old QR in follow mode: straight to today's negotiation
                    return self._redirect(f"/judge?run={cur}")
                return self._deny(410, "other_run" if self._api() else "ended", STATES["ended"][1])
            elif not asked:
                if u.path == "/judge" and follow:
                    return self._redirect(f"/judge?run={cur}")
                if body is not None:
                    body["run"] = cur
                elif u.path != "/static/molbhav.css":
                    q["run"] = [cur]
            if u.path == "/media" and not _in_run(q.get("path", [""])[0], cur or ""):
                return self._deny(403, "not_here", "not part of this negotiation")
            me = self.holder or self.new_holder
            if u.path in ("/api/judge/claim", "/api/judge/release"):
                body["holder"] = me  # the phone's own id, never one the page sends
            if u.path == "/media" and not _media_mine(cur or "", q.get("path", [""])[0], me):
                return self._deny(403, "not_here", "not part of your conversation")
            if u.path in WRITES or u.path in READS:  # reads are claim-checked exactly like writes (world, 2026-12-16)
                sup = (body or {}).get("supplier") if body is not None else q.get("supplier", [""])[0]
                claimed, h = whose(cur, sup or "")
                if not claimed:
                    return self._deny(403, "claim_first", "Pick your supplier first: open the judge page.")
                if h != me:
                    return self._deny(409, "taken", "Another judge is playing this supplier.")
            if u.path in WRITES:
                if u.path == "/api/supplier/upload" and (self._length() or 0) > MAX_BODY:
                    return self._deny(413, "too_big", "file too large")
                if not budget.take(WRITES[u.path]):
                    return self._deny(429, "cap", STATES["cap"][1].format(cap=budget.cap), cap=budget.cap)
                self.took = WRITES[u.path]
            q.pop("t", None)  # the token stops here
            return u.path + ("?" + urlencode(q, doseq=True) if q else ""), body

        def _redirect(self, where: str):
            self._note(302, "redirect")
            self.send_response(302)
            self.send_header("location", where)
            self._cookie_headers()
            self.end_headers()

        def _cookie_headers(self):
            q = parse_qs(urlparse(self.path).query)
            # Secure once the request came through the tunnel (https outside); plain on the local try-it-first link
            sec = "; Secure" if self.headers.get("CF-Connecting-IP") or self.headers.get("X-Forwarded-Proto") == "https" \
                else ""
            if "t" in q:  # the first page: keep the code in a cookie so the page's own calls carry it
                self.send_header("set-cookie", f"{COOKIE}={token}; Path=/; HttpOnly; SameSite=Lax{sec}")
            if "t" in q:  # not HttpOnly: the judge page reads it to hide the owner-console link, which 404s here
                self.send_header("set-cookie", f"molbhav_pub=1; Path=/; SameSite=Lax{sec}")
            if getattr(self, "new_holder", ""):
                self.send_header("set-cookie", f"{HOLDER}={self.new_holder}; Path=/; HttpOnly; SameSite=Lax{sec}")

        def _forward(self, method: str, path: str, body: bytes | None):
            try:
                c = http.client.HTTPConnection(*upstream, timeout=60)
                keep = ("content-type", "range") + (("x-hub-signature-256",) if urlparse(path).path == WA_HOOK else ())
                hdrs = {k: v for k, v in self.headers.items() if k.lower() in keep}
                hdrs[VIA] = "1"  # ours, never the client's (not in `keep`): the console refuses owner routes with it
                if body is not None:
                    hdrs["content-length"] = str(len(body))
                c.request(method, path, body=body, headers=hdrs)
                r = c.getresponse()
                data = r.read()
                c.close()
            except (OSError, http.client.HTTPException):
                if getattr(self, "took", 0):
                    budget.give_back(self.took)
                return self._deny(502, "upstream_down", STATES["upstream_down"][1])
            self._note(r.status)
            self.send_response(r.status)
            for k, v in r.getheaders():
                if k.lower() in ("content-type", "cache-control", "retry-after", "accept-ranges", "content-range"):
                    self.send_header(k, v)
            self._cookie_headers()
            self.send_header("x-content-type-options", "nosniff")
            self.send_header("referrer-policy", "no-referrer")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if urlparse(self.path).path == "/api/public/warm":  # FH51: no run data, only whether the models still warm
                data = json.dumps(warm_state()).encode()
                self.send_response(200)
                self.send_header("content-type", "application/json")
                self.send_header("cache-control", "no-store")
                self.send_header("content-length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            got = self._check(False)
            if got:  # pre-warm starts with the guard (DECISIONS 22:45); a page load no longer triggers it
                self._forward("GET", got[0], None)

        def do_POST(self):
            self.took = 0
            got = self._check(True)
            if not got:
                return
            path, body = got
            if body is not None:
                return self._forward("POST", path, json.dumps(body).encode())
            n = self._length() or 0
            self._forward("POST", path, self.rfile.read(n) if n else b"")

    return G


WARM_S = 35  # sie FS50 rerun: the pre-warm took 33-34 s wall (bench/results/prewarm-2026-12-14-rerun/SUMMARY.md)
_WARM: dict = {"t0": None, "thread": None}


def _prewarm():
    """sie FS50: warm the SIE models before the first judge's turn, only when MOLBHAV_PREWARM=1 (final_day sets it,
    DECISIONS 22:45). Called once, when the guard starts; sie's start_background runs once per process. Never fails
    the guard."""
    if os.environ.get("MOLBHAV_PREWARM", "").lower() not in ("1", "true", "yes", "on"):
        return None
    try:
        from molbhav.sie import prewarm

        t = prewarm.start_background()
    except Exception:  # noqa: BLE001 - a warm-up that can't start is not worth a judge's error page
        return None
    if t is not None:
        _WARM.update(t0=time.time(), thread=t)
    return t


def warm_state(now: float | None = None) -> dict:
    """What a judge's page shows while the pre-warm runs: {warming, ready_in_s}. Warming only while sie's thread is
    alive and for at most 2 x WARM_S (a stuck warm-up never keeps the band up); the estimate never goes below 5 s."""
    t, t0 = _WARM["thread"], _WARM["t0"]
    if t is None or t0 is None or not t.is_alive():
        return {"warming": False, "ready_in_s": 0}
    gone = (now or time.time()) - t0
    if gone > 2 * WARM_S:
        return {"warming": False, "ready_in_s": 0}
    return {"warming": True, "ready_in_s": int(max(5, round(WARM_S - gone)))}


def serve(run: str | None, upstream_port: int, port: int, rate: int = 40, posts: int = 12, follow: bool = False,
          budget_usd: float = BUDGET_USD, token: str | None = None, hours: float = 8.0) -> None:
    """Serve the guard on 127.0.0.1 only. The token comes from MOLBHAV_PUBLIC_TOKEN when final_day starts it (so it
    is not on a command line), else a fresh one."""
    c = _console()
    token = token or os.environ.get("MOLBHAV_PUBLIC_TOKEN") or secrets.token_urlsafe(16)
    sized = cap_from_cost(budget_usd)
    c.live_root().mkdir(parents=True, exist_ok=True)
    cap = SessionCap(sized["cap"], c.live_root() / "public_used.json")
    srv = ThreadingHTTPServer(("127.0.0.1", port), make_guard(
        None if follow else run, token, ("127.0.0.1", upstream_port), Limiter(rate, posts), cap,
        follow=c.active_run if follow else None, expires_at=time.time() + hours * 3600,
        log=c.live_root() / "judge-side.jsonl"))
    which = "whichever negotiation is live" if follow else run
    print(f"guard for {which}: only the judge and supplier pages pass, everything else is 404", flush=True)
    print(f"message cap {cap.cap} for the session ({cap.used} used): {sized['trail']} [{sized['source']}]", flush=True)
    print(f"judge-side log (no codes in it): {c.live_root() / 'judge-side.jsonl'}", flush=True)
    print(f"local link (try it first): http://127.0.0.1:{port}/judge?t={token}", flush=True)
    print("to publish it, the user would run (NOT run by this script):", flush=True)
    print(f"  cloudflared tunnel --no-autoupdate --url http://127.0.0.1:{port}", flush=True)
    if _prewarm() is not None:
        print("SIE pre-warm started (MOLBHAV_PREWARM=1)", flush=True)
    srv.serve_forever()
