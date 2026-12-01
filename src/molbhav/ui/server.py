"""Local server for the screen: 127.0.0.1 only. JSON API + one static page."""

from __future__ import annotations

import json
import mimetypes
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from molbhav.ui import data

STATIC = Path(__file__).parent / "static" / "index.html"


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

        def do_GET(self):
            u = urlparse(self.path)
            q = parse_qs(u.query)
            c = data.connect(db)
            try:
                if u.path == "/":
                    self.send_response(200)
                    self.send_header("content-type", "text/html; charset=utf-8")
                    self.end_headers()
                    self.wfile.write(STATIC.read_bytes())
                elif u.path == "/api/runs":
                    self._json({"runs": data.runs(c), "default": default_run})
                elif u.path == "/api/view":
                    self._json(data.view(c, q.get("run", [default_run or ""])[0], buyer, catalogue,
                                         Path(db).resolve().parent))
                elif u.path == "/media":
                    p = data.media_path(q.get("path", [""])[0], repo_root, extra_roots)
                    if p is None:
                        self.send_error(404)
                        return
                    self.send_response(200)
                    self.send_header("content-type", mimetypes.guess_type(p.name)[0] or "application/octet-stream")
                    self.send_header("x-content-type-options", "nosniff")
                    self.end_headers()
                    self.wfile.write(p.read_bytes())
                else:
                    self.send_error(404)
            finally:
                c.close()

        def do_POST(self):
            n = int(self.headers.get("content-length", 0))
            try:
                body = json.loads(self.rfile.read(n) or b"{}")
            except json.JSONDecodeError:
                self.send_error(400)
                return
            c = data.connect(db)
            now = datetime.now(UTC).isoformat()
            try:
                if self.path == "/api/decide":
                    data.decide(c, body["run"], body["ref"], body.get("kind", ""), body["decision"], now)
                elif self.path == "/api/say":
                    data.say(c, body["run"], body["thread_id"], body["text"], now)
                else:
                    self.send_error(404)
                    return
                self._json({"ok": True})
            except (KeyError, ValueError) as exc:
                self._json({"ok": False, "error": str(exc)}, 400)
            finally:
                c.close()

        def log_message(self, *a):
            pass

    return H


def serve(db, buyer, catalogue, repo_root: Path, run: str | None, port: int = 8765,
          extra_roots: tuple[Path, ...] = ()) -> None:
    srv = ThreadingHTTPServer(("127.0.0.1", port),
                              make_handler(db, buyer, catalogue, repo_root, run, extra_roots))
    print(f"http://127.0.0.1:{port}/")
    srv.serve_forever()
