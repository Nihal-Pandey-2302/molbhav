"""Local server for the screen: 127.0.0.1 unless `--host` says otherwise (judges' phones on the same Wi-Fi).
JSON API + static pages."""

from __future__ import annotations

import json
import mimetypes
import os
import re
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from molbhav.ui import assets, console, data, public, wa

STATIC = Path(__file__).parent / "static" / "index.html"
CONSOLE = Path(__file__).parent / "static" / "console.html"
SUPPLIER = Path(__file__).parent / "static" / "supplier.html"
JUDGE = Path(__file__).parent / "static" / "judge.html"
TRY = Path(__file__).parent / "static" / "try.html"  # FH21: the judges' 60-second card
STAGE = Path(__file__).parent / "static" / "stage.html"  # DECISIONS 22:15: the livestream's read-only stage view


def via_guard_ok(method: str, path: str) -> bool:
    """A request the public guard forwarded (it sets `public.VIA`) may reach only what the guard allow-lists: the
    judge and supplier side and the WhatsApp hook. Owner routes, the phones panel included, refuse it even if the
    guard's own list were ever wrong (defence in depth)."""
    if path == public.WA_HOOK:
        return True
    if method == "POST":
        return path in public.POSTS
    return path in public.PAGES + public.GETS or assets.is_asset(path)


def make_handler(db: str | Path, buyer: dict, catalogue: list[dict], repo_root: Path,
                 default_run: str | None = None,
                 extra_roots: tuple[Path, ...] = ()):
    class H(BaseHTTPRequestHandler):
        def _json(self, obj, code=200):
            body = json.dumps(obj, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header("content-type", "application/json; charset=utf-8")
            self.end_headers()
            self.wfile.write(body)

        def _run_db(self, run: str):
            """A live session has its own run.db under MOLBHAV_LIVE_DIR; any other run is in the server's db."""
            return console.live_db(run) or Path(db)

        def _console_get(self, u, q) -> bool:
            run = q.get("run", [""])[0]
            if u.path in ("/console", "/stage"):
                self.send_response(200)
                self.send_header("content-type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write((CONSOLE if u.path == "/console" else STAGE).read_bytes())
            elif u.path == "/api/console/config":
                self._json(console.config(console.world_dir(repo_root)) | {"wa": wa.status()})  # bridge on/off only
            elif u.path == "/api/console/settings":
                self._json(console.get_settings())
            elif u.path == "/api/console/limits":
                self._json(console.limits_info() or {"limits": [], "hard_stop_at": None, "quiet_hours": None})
            elif u.path == "/api/console/money":
                self._json(console.money(console.world_dir(repo_root)))
            elif u.path == "/api/console/purchases":
                self._json(console.purchases(console.world_dir(repo_root)))
            elif u.path == "/api/console/sie":
                rdb = self._run_db(run)
                self._json(console.sie_feed(run, None if console.live_db(run) else Path(rdb).resolve().parent))
            elif u.path == "/api/console/siecard":
                rdb = self._run_db(run)
                self._json(console.sie_card(run, None if console.live_db(run) else Path(rdb).resolve().parent))
            elif u.path == "/api/console/session":
                st = console.live_status(run)
                self._json(st | {"working": console.working(run), "arrivals": console.arrivals(run)} if st
                           else {"run_id": run, "status": "recorded"})
            elif u.path == "/api/console/saved":  # the stage's "saved so far" (agent's ledger figure, or None)
                self._json({"saved": console.saved(run), "first": console.first_quotes(run)})
            elif u.path == "/api/console/replay":
                self._json(console.replay_info(run or None))
            elif u.path == "/api/console/events":
                self._json(console.events_since(run, int(q.get("since", ["0"])[0])))
            elif u.path == "/api/console/actions":
                self._json({"actions": console.owner_actions(run)})
            elif u.path == "/api/console/questions":
                self._json({"questions": console.owner_questions(run)})
            elif assets.is_asset(u.path):  # the stylesheet and the vendored fonts (FH54)
                got = assets.load(u.path)
                if got is None:
                    return False
                body, ctype, cache = got
                self.send_response(200)
                self.send_header("content-type", ctype)
                self.send_header("cache-control", cache)
                self.end_headers()
                self.wfile.write(body)
            elif u.path == "/supplier":
                self.send_response(200)
                self.send_header("content-type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(SUPPLIER.read_bytes())
            elif u.path == "/api/supplier/thread":
                self._json(console.supplier_thread(run, q.get("supplier", [""])[0]))
            elif u.path == "/judge":
                self.send_response(200)
                self.send_header("content-type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(JUDGE.read_bytes())
            elif u.path == "/try":
                self.send_response(200)
                self.send_header("content-type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(TRY.read_bytes())
            elif u.path == "/api/judge/breakit":
                from molbhav.ui import breakit

                self._json(breakit.panel())
            elif u.path == "/api/judge/link":
                self._json({"url": console.judge_link(run or None)})
            elif u.path == "/api/judge/personas":
                self._json(console.judge_personas(run or None))
            elif u.path == "/api/qr":
                try:
                    svg = console.qr_svg(q.get("text", [""])[0])
                except ValueError as e:
                    self._json({"ok": False, "error": str(e)}, 400)
                    return True
                self.send_response(200)
                self.send_header("content-type", "image/svg+xml")
                self.send_header("cache-control", "max-age=3600")
                self.end_headers()
                self.wfile.write(svg)
            else:
                return False
            return True

        def _wa_answer(self, status: int, body: bytes, ctype: str) -> None:
            self.send_response(status)
            self.send_header("content-type", ctype)
            self.send_header("content-length", str(len(body)))
            self.send_header("cache-control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _wa_admin(self, method: str, path: str, body: dict | None = None) -> None:
            from molbhav.ui import wa_admin

            st, out = wa_admin.handle(method, path, self.headers, self.client_address[0], body)
            self._wa_answer(st, json.dumps(out, ensure_ascii=False).encode(), "application/json; charset=utf-8")

        def _via_refused(self, method: str, path: str) -> bool:
            if self.headers.get(public.VIA) is None or via_guard_ok(method, path):
                return False
            self._wa_answer(404, b'{"ok": false, "error": "not here"}', "application/json")
            return True

        def do_GET(self):
            u = urlparse(self.path)
            q = parse_qs(u.query)
            if self._via_refused("GET", u.path):
                return
            if u.path == "/api/wa/phones":  # the owner's WhatsApp phones panel: local only, password (DECISIONS 22:30)
                self._wa_admin("GET", u.path)
                return
            if u.path == "/wa/webhook":  # the WhatsApp bridge's handshake (DECISIONS 2026-12-15 20:45); 404 while it is off
                st, text = wa.verify(q)
                self._wa_answer(st, text.encode(), "text/plain; charset=utf-8")
                return
            if u.path.startswith(("/api/console", "/api/supplier", "/api/judge", "/api/qr")) or u.path in (
                    "/console", "/supplier", "/judge", "/try", "/stage") or assets.is_asset(u.path):
                if not self._console_get(u, q):
                    self.send_error(404)
                return
            c = data.connect(db)
            try:
                if u.path == "/":
                    self.send_response(200)
                    self.send_header("content-type", "text/html; charset=utf-8")
                    self.end_headers()
                    self.wfile.write(STATIC.read_bytes())
                elif u.path == "/api/runs":
                    self._json({"runs": console.live_runs() + data.runs(c), "default": default_run, "resumed": RESUMED})
                elif u.path == "/api/view":
                    run = q.get("run", [default_run or ""])[0]
                    rdb = self._run_db(run)
                    rc = data.connect(rdb)
                    rdir = Path(rdb).resolve().parent
                    try:
                        if data.is_basket(rdir):  # agent FA12: one child session per item
                            self._json(data.basket_view(rc, run, buyer, catalogue, rdir))
                        else:
                            self._json(data.view(rc, run, buyer, catalogue, rdir))
                    finally:
                        rc.close()
                elif u.path == "/media":
                    p = data.media_path(q.get("path", [""])[0], repo_root, (*extra_roots, console.live_root(), console.replay_root()))
                    if p is None:
                        self.send_error(404)
                        return
                    body = p.read_bytes()
                    # byte ranges: the browser reads a voice note's length from its end before it plays
                    m = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range", "").strip())
                    lo, hi = 0, len(body) - 1
                    if m and (m[1] or m[2]):
                        lo, hi = (int(m[1]), min(int(m[2] or hi), hi)) if m[1] else (max(0, len(body) - int(m[2])), hi)
                        if lo > hi:
                            self.send_response(416)
                            self.send_header("content-range", f"bytes */{len(body)}")
                            self.end_headers()
                            return
                    self.send_response(206 if m and (m[1] or m[2]) else 200)
                    self.send_header("content-type", mimetypes.guess_type(p.name)[0] or "application/octet-stream")
                    self.send_header("x-content-type-options", "nosniff")
                    self.send_header("accept-ranges", "bytes")
                    self.send_header("content-length", str(hi - lo + 1))
                    if m and (m[1] or m[2]):
                        self.send_header("content-range", f"bytes {lo}-{hi}/{len(body)}")
                    self.end_headers()
                    self.wfile.write(body[lo:hi + 1])
                else:
                    self.send_error(404)
            finally:
                c.close()

        def _console_post(self, path: str, body: dict):
            if path == "/api/console/parse":
                cfg = console.config(console.world_dir(repo_root))
                return console.understand(body.get("text", ""), cfg["catalogue"], cfg["buyer"]["site_address"])
            if path == "/api/console/start":
                return console.live_start(body)
            if path == "/api/console/stop":
                return {"ok": console.live_stop(body["run"])}
            if path == "/api/console/owner_action":
                return console.owner_action(body["run"], body["kind"], body.get("supplier"), body.get("body") or {})
            if path == "/api/console/ask":
                return console.ask(body.get("question", ""), console.world_dir(repo_root))
            if path == "/api/console/buy_again":
                return console.buy_again(str(body["po_id"]))
            if path == "/api/console/answer":
                return {"ok": console.answer_question(body["run"], int(body["id"]), body["answer"])}
            if path == "/api/supplier/say":
                return console.say_as_supplier(body["run"], body["supplier"], body["text"])
            if path == "/api/console/settings":
                return console.put_settings(body)
            if path == "/api/console/money":
                return console.put_money(body, console.world_dir(repo_root))
            if path == "/api/judge/claim":
                return console.judge_claim(body.get("run", ""), body.get("persona", ""), body.get("holder") or None)
            if path == "/api/judge/release":
                return console.judge_release(body.get("run", ""), body.get("holder") or None)
            if path == "/api/judge/reset":
                return console.judge_reset()
            raise ValueError("unknown console call")

        def _upload(self, u, q) -> None:
            n = int(self.headers.get("content-length", 0))
            if n > console.MAX_UPLOAD:
                left = min(n, 64 * 2**20)  # drain it (in chunks, up to 64 MB) so the phone gets the answer, not a reset
                while left > 0:
                    got = self.rfile.read(min(left, 2**20))
                    if not got:
                        break
                    left -= len(got)
                self.close_connection = True
                self._json({"ok": False, "code": "size", "mb": round(n / 2**20, 1),
                            "error": "the file is larger than 12 MB"}, 413)
                return
            payload = self.rfile.read(n)
            ro = console.read_only(q.get("run", [""])[0])
            if ro:
                self._json({"ok": False, "error": ro, "code": "read_only"}, 409)
                return
            try:
                self._json(console.save_upload(q["run"][0], q["supplier"][0], q["kind"][0], q.get("name", [""])[0],
                                               payload, q.get("text", [""])[0]))
            except (KeyError, ValueError) as exc:
                self._json({"ok": False, "error": str(exc), "code": getattr(exc, "code", None),
                            **getattr(exc, "facts", {})}, 400)

        def do_POST(self):
            u = urlparse(self.path)
            if self._via_refused("POST", u.path):
                self.close_connection = True  # the body is left unread
                return
            if u.path == "/wa/webhook":  # raw body and signature header passed on untouched; the HMAC check is world's
                try:
                    n = int(self.headers.get("content-length") or 0)
                except ValueError:
                    n = -1
                if n < 0 or n > wa.MAX_BODY:
                    self.close_connection = True
                    self._wa_answer(413 if n > 0 else 400, b'{"ok": false}', "application/json")
                    return
                st, out = wa.receive(self.rfile.read(n), self.headers.get("X-Hub-Signature-256", ""))
                self._wa_answer(st, json.dumps(out).encode(), "application/json")
                return
            if u.path in ("/api/wa/phones", "/api/wa/phones/remove"):
                try:
                    n = int(self.headers.get("content-length") or 0)
                    body = json.loads(self.rfile.read(min(n, 4096)) or b"{}") if 0 <= n <= 4096 else None
                except (ValueError, json.JSONDecodeError):
                    body = None
                if not isinstance(body, dict):
                    self._wa_answer(400, b'{"ok": false}', "application/json")
                    return
                self._wa_admin("POST", u.path, body)
                return
            if u.path == "/api/supplier/upload":
                self._upload(u, parse_qs(u.query))
                return
            if u.path == "/api/console/transcribe":
                n = int(self.headers.get("content-length", 0))
                q = parse_qs(u.query)
                try:
                    self._json(console.transcribe(self.rfile.read(min(n, console.MAX_UPLOAD + 1)),
                                                  q.get("fmt", ["webm"])[0], q.get("lang", [""])[0] or None))
                except (ValueError, RuntimeError) as exc:
                    self._json({"ok": False, "error": str(exc)}, 400)
                return
            n = int(self.headers.get("content-length", 0))
            try:
                body = json.loads(self.rfile.read(n) or b"{}")
            except json.JSONDecodeError:
                self.send_error(400)
                return
            now = datetime.now(UTC).isoformat()
            ro = console.read_only(str(body.get("run") or ""))  # FH25 replay, FH50 a copied session: never written to
            if ro:
                self._json({"ok": False, "error": ro, "code": "read_only"}, 409)
                return
            if self.path.startswith(("/api/console/", "/api/supplier/", "/api/judge/")):
                try:
                    self._json(self._console_post(self.path, body))
                except console.Taken as exc:  # FH47: another judge holds this supplier; the page shows "taken"
                    self._json({"ok": False, "state": "taken", "error": str(exc)}, 409)
                except (KeyError, ValueError) as exc:
                    self._json({"ok": False, "error": str(exc)}, 400)
                except Exception as exc:  # noqa: BLE001  (SIE down or busy: say so on the page, keep the console up)
                    self._json({"ok": False, "error": f"{type(exc).__name__}: {exc}"[:300]}, 503)
                return
            c = data.connect(self._run_db(body.get("run", "")))
            try:
                if self.path == "/api/decide":
                    data.decide(c, body["run"], body["ref"], body.get("kind", ""), body["decision"], now)
                elif self.path == "/api/say":
                    data.say(c, body["run"], body["thread_id"], body["text"], now)
                else:
                    self.send_error(404)
                    return
                self._json({"ok": True})
            except data.NotRaised as exc:  # sie FS49: no pre-approving a card that was never shown
                self._json({"ok": False, "error": str(exc)}, 404)
            except data.AlreadyDecided as exc:  # sie FS49: another tab decided first; say what stands
                self._json({"ok": False, "error": str(exc), "decision": exc.decision}, 409)
            except (KeyError, ValueError) as exc:
                self._json({"ok": False, "error": str(exc)}, 400)
            finally:
                c.close()

        def log_message(self, *a):
            pass

    return H


RESUME_MAX_AGE_S = 2 * 3600  # only sessions started this recently are resumed (coord, 2026-12-14)
RESUMED: list[str] = []  # live sessions this console restarted at start (agent FA28), shown once to the owner


def resume_sessions() -> list[str]:
    """Restart the worker of every live session that died mid-negotiation; never fatal for the console."""
    from molbhav.agent.live import resume_all
    if os.environ.get("MOLBHAV_NO_RESUME"):  # review and demo drivers serve copied sessions: never restart those
        RESUMED.clear()
        return RESUMED
    import calendar
    import inspect
    import re as _re
    import sqlite3
    import time as _time
    root = console.live_root()
    # FH50 (coord): only sessions this root's index says were started in this very folder are ever resumed. No index:
    # not the day's root of record (a scratch copy, a review folder), so nothing is. One going session that is not of
    # record (a copy dropped into the day's root) and agent's resume_all cannot be told to skip it: resume nothing.
    idx = console.index_of_record(root)
    if idx is None:
        if _going(root) and os.environ.get("MOLBHAV_LIVE_DIR"):  # the default root with no index: nothing to say
            print(f"note: not resuming: {_tilde(root)} has no {console.INDEX}, so it is not a live root this console "
                  f"started sessions in (a copy?); its sessions are shown read-only where an index exists", flush=True)
        RESUMED.clear()
        return RESUMED
    strays = [n for n in _going(root) if not console.of_record(n, root)]
    params = inspect.signature(resume_all).parameters
    if "only" in params:
        try:
            RESUMED[:] = resume_all(root, max_age_s=RESUME_MAX_AGE_S,
                                    only=[n for n in idx if console.of_record(n, root)])
        except Exception as e:  # noqa: BLE001
            print(f"note: could not resume live sessions: {type(e).__name__}", flush=True)
            RESUMED.clear()
        return _said(RESUMED)
    if strays:
        print(f"note: not resuming: {len(strays)} session(s) here were not started in this folder "
              f"({', '.join(strays[:3])}); they are shown read-only", flush=True)
        RESUMED.clear()
        return RESUMED
    try:
        if "max_age_s" in params:
            RESUMED[:] = resume_all(root, max_age_s=RESUME_MAX_AGE_S)
            return _said(RESUMED)
        # until agent's resume_all takes an age limit: resume nothing if an old session is still marked as going,
        # so a rehearsal left 'running' days ago never wakes up on the day
        stale = []
        for d in sorted(root.glob("live-*")) if root.is_dir() else []:
            m = _re.match(r"live-(\d{8}-\d{6})", d.name)
            if not m or not (d / "run.db").exists():
                continue
            age = _time.time() - calendar.timegm(_time.strptime(m.group(1), "%Y%m%d-%H%M%S"))  # run ids are UTC
            if age <= RESUME_MAX_AGE_S:
                continue
            try:
                c = sqlite3.connect(f"file:{d / 'run.db'}?mode=ro", uri=True, timeout=2)
                row = c.execute("select status from sessions limit 1").fetchone()
                c.close()
            except sqlite3.Error:
                continue
            if row and row[0] in ("starting", "running", "waiting_owner", "warming models"):
                stale.append(d.name)
        if stale:
            print(f"note: not resuming: {len(stale)} session(s) older than {RESUME_MAX_AGE_S // 3600} h are still "
                  f"marked as going ({', '.join(stale[:3])}); start the day with a fresh MOLBHAV_LIVE_DIR", flush=True)
            RESUMED.clear()
            return RESUMED
        RESUMED[:] = resume_all(root)
    except Exception as e:  # noqa: BLE001  (a failed resume must not stop the console from starting)
        print(f"note: could not resume live sessions: {type(e).__name__}", flush=True)
        RESUMED.clear()
    return _said(RESUMED)


def _tilde(p: Path) -> str:
    """A path as the owner would type it: the home folder as ~, so a printed note never shows the user's name."""
    s, home = str(p), str(Path.home())
    return "~" + s[len(home):] if s == home or s.startswith(home + os.sep) else s


def _going(root: Path) -> list[str]:
    """Session folders under root whose run.db still says the negotiation is going (what a resume would restart)."""
    import sqlite3
    out = []
    for d in sorted(root.glob("live-*")) if root.is_dir() else []:
        if not (d / "run.db").exists():
            continue
        try:
            c = sqlite3.connect(f"file:{d / 'run.db'}?mode=ro", uri=True, timeout=2)
            row = c.execute("select status from sessions limit 1").fetchone()
            c.close()
        except sqlite3.Error:
            continue
        if row and row[0] in ("starting", "running", "waiting_owner", "warming models"):
            out.append(d.name)
    return out


def _said(runs: list[str]) -> list[str]:
    if runs:
        print(f"resumed {len(runs)} negotiation(s) after a restart: {', '.join(runs)}", flush=True)
    return runs


def serve(db, buyer, catalogue, repo_root: Path, run: str | None, port: int = 8765,
          extra_roots: tuple[Path, ...] = (), host: str = "127.0.0.1") -> None:
    srv = ThreadingHTTPServer((host, port),
                              make_handler(db, buyer, catalogue, repo_root, run, extra_roots))
    if host not in ("127.0.0.1", "localhost", "::1"):
        print(f"note: listening on {host}: anyone on this network can open the console and the supplier pages")
    resume_sessions()
    base = f"http://{'127.0.0.1' if host in ('0.0.0.0', '::') else host}:{port}"
    print(f"open {base}/console?run={run}" if run else f"open {base}/console")
    srv.serve_forever()
