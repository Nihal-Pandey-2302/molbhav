"""The owner's WhatsApp phones panel (DECISIONS 2026-12-15 22:30): local only, password-gated, numbers masked, on world's
directory API. Nothing here talks to Meta or to a real number."""
import json
import sqlite3
import threading
import time
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from molbhav.ui import console, fixture, wa, wa_admin
from molbhav.ui.server import make_handler
from molbhav.world.transport.whatsapp import MockWhatsApp, WaSettings, WhatsAppCloud

ROOT = Path(__file__).resolve().parents[2]
PW = "phones-pw"
NUM = "+91 98765 43210"  # made up


@pytest.fixture
def srv(tmp_path, monkeypatch):
    monkeypatch.setenv("MOLBHAV_LIVE_DIR", str(tmp_path / "live"))
    monkeypatch.setenv("MOLBHAV_PARSER", "rules")
    monkeypatch.setenv("MOLBHAV_WA_DIRECTORY", str(tmp_path / "wa" / "directory.json"))
    monkeypatch.setenv("MOLBHAV_WA_ADMIN_PASSWORD", PW)
    monkeypatch.delenv("MOLBHAV_WA_SLOTS", raising=False)
    monkeypatch.setattr(console, "_agent_live", lambda: None)
    wa_admin.reset()
    db = tmp_path / "f.db"
    fixture.build(db)
    s = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(db, fixture.BUYER, fixture.CATALOGUE, ROOT, "fixture-run"))
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{s.server_port}"
    s.shutdown()
    wa.use(None)
    wa_admin.reset()


def _req(url, body=None, pw=PW, headers=None):
    h = {"x-molbhav-admin": pw, **(headers or {})} if pw is not None else dict(headers or {})
    data = None if body is None else json.dumps(body).encode()
    if data is not None:
        h["content-type"] = "application/json"
    try:
        r = urllib.request.urlopen(urllib.request.Request(url, data, h, method="POST" if data is not None else "GET"))
        raw = r.read()
        return r.status, raw
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def _j(raw):
    return json.loads(raw)


def test_off_without_a_password_and_the_console_says_so(srv, monkeypatch):
    monkeypatch.setenv("MOLBHAV_WA_ADMIN_PASSWORD", "")
    assert _req(srv + "/api/wa/phones")[0] == 404
    assert _j(_req(srv + "/api/console/config", pw=None)[1])["wa"]["admin"] is False
    monkeypatch.setenv("MOLBHAV_WA_ADMIN_PASSWORD", PW)
    assert _j(_req(srv + "/api/console/config", pw=None)[1])["wa"] == {"on": False, "admin": True, "slots": []}  # no password or number


def test_wrong_password_is_refused_and_five_in_a_row_lock_it_for_a_minute(srv):
    assert _req(srv + "/api/wa/phones", pw="nope")[0] == 403
    assert _req(srv + "/api/wa/phones", pw=None)[0] == 403
    for _ in range(4):
        _req(srv + "/api/wa/phones", pw="nope")
    assert _req(srv + "/api/wa/phones")[0] == 429  # even the right one, until the minute is up
    wa_admin.reset()
    assert _req(srv + "/api/wa/phones")[0] == 200


def test_add_and_remove_never_echo_a_full_number(srv, tmp_path):
    st, raw = _req(srv + "/api/wa/phones", {"name": "Asha", "number": NUM})
    body = _j(raw)
    assert st == 200 and body["slot"] == "S02" and body["used"] == 1 and body["cap"] == 5
    assert body["mapped"] == [{"slot": "S02", "name": "Asha", "number": "•••• 3210", "run": None}]
    assert "9876543210" not in raw.decode() and "98765" not in raw.decode()
    assert "No negotiation is open" in body["joined"]["text"] and len(body["steps"]) == 4
    assert "Manage phone number list" in " ".join(body["steps"])
    st, raw = _req(srv + "/api/wa/phones", {"name": "Ravi", "number": NUM})  # the same number again
    assert st == 400 and "already" in _j(raw)["error"] and "9876543210" not in raw.decode()
    saved = json.loads((tmp_path / "wa" / "directory.json").read_text())
    assert saved["S02"]["number"] == "919876543210"  # the file keeps it; nothing the panel answers does
    st, raw = _req(srv + "/api/wa/phones/remove", {"slot": "S02"})
    assert st == 200 and _j(raw)["used"] == 0


def test_five_is_meta_s_cap(srv):
    for i in range(5):
        assert _req(srv + "/api/wa/phones", {"name": f"P{i}", "number": f"91900000{i:04d}"})[0] == 200
    st, raw = _req(srv + "/api/wa/phones", {"name": "Six", "number": "919000009999"})
    assert st == 400 and "5 phones" in _j(raw)["error"] and _j(_req(srv + "/api/wa/phones")[1])["free"] == []


def test_a_request_through_a_proxy_never_reaches_the_panel(srv):
    for h in ("X-Forwarded-For", "CF-Connecting-IP", "Forwarded"):
        assert _req(srv + "/api/wa/phones", headers={h: "203.0.113.9"})[0] == 404
    assert wa_admin.local("10.0.0.5", {}) is False and wa_admin.local("127.0.0.1", {}) is True


def test_the_console_refuses_owner_routes_that_came_through_the_guard(srv):
    """Defence in depth: the guard marks what it forwards; the console then serves only the guard's own allow-list."""
    from molbhav.ui import public
    from molbhav.ui.server import via_guard_ok

    via = {public.VIA: "1"}
    assert _req(srv + "/api/wa/phones", headers=via)[0] == 404
    assert _req(srv + "/api/wa/phones", {"name": "X", "number": NUM}, headers=via)[0] == 404
    assert _req(srv + "/api/wa/phones")[0] == 200  # the same request straight from this machine still works
    for path in ("/console", "/api/console/config", "/api/runs", "/", "/api/qr?text=x"):
        assert _req(srv + path, pw=None, headers=via)[0] == 404, path
        assert _req(srv + path, pw=None)[0] == 200, path
    assert _req(srv + "/api/console/settings", {"x": 1}, pw=None, headers=via)[0] == 404
    assert _req(srv + "/judge", pw=None, headers=via)[0] == 200  # the judge side stays reachable through the guard
    assert all(via_guard_ok("GET", p) for p in public.PAGES + public.GETS + (public.WA_HOOK,))
    assert all(via_guard_ok("POST", p) for p in public.POSTS + (public.WA_HOOK,))
    assert not via_guard_ok("POST", "/api/wa/phones") and not via_guard_ok("GET", "/api/console/live")
    assert wa_admin.local("127.0.0.1", via) is False


def test_the_guard_marks_every_request_it_forwards_and_drops_a_forged_mark(tmp_path):
    """The guard sets its own header (a client's copy is never passed on) on the requests it forwards."""
    from http.server import BaseHTTPRequestHandler

    from molbhav.ui import public

    seen = []

    class Up(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            seen.append(self.headers.get_all(public.VIA))
            self.send_response(200)
            self.send_header("content-type", "text/css")
            self.end_headers()
            self.wfile.write(b"x")

    up = ThreadingHTTPServer(("127.0.0.1", 0), Up)
    threading.Thread(target=up.serve_forever, daemon=True).start()
    g = ThreadingHTTPServer(("127.0.0.1", 0), public.make_guard("r", "sekret", ("127.0.0.1", up.server_port)))
    threading.Thread(target=g.serve_forever, daemon=True).start()
    try:
        st, _ = _req(f"http://127.0.0.1:{g.server_port}/static/molbhav.css", pw=None, headers={public.VIA: "0"})
        assert st == 200 and seen == [["1"]]
    finally:
        g.shutdown()
        up.shutdown()


@pytest.mark.flaky(reruns=2, reruns_delay=1)  # store race: the mock worker and the server open a new run.db at once; "pragma journal_mode=wal" can raise "database is locked" on a busy runner
def test_the_public_guard_never_forwards_the_panel(srv):
    from molbhav.ui.public import make_guard

    run = console.live_start({"item": {"sku": "TMT-12-FE500D"}, "suppliers": {"S10": "human"}})["run_id"]
    port = int(srv.rsplit(":", 1)[1])
    g = ThreadingHTTPServer(("127.0.0.1", 0), make_guard(run, "sekret", ("127.0.0.1", port)))
    threading.Thread(target=g.serve_forever, daemon=True).start()
    gb = f"http://127.0.0.1:{g.server_port}"
    try:
        for path in ("/api/wa/phones", "/api/wa/phones?t=sekret"):
            assert _req(gb + path)[0] in (403, 404)
            assert _req(gb + path, {"name": "X", "number": NUM})[0] in (403, 404)
    finally:
        g.shutdown()


def _wait_live(run):
    for _ in range(80):
        if console.live_db(run) and console.live_status(run):
            return
        time.sleep(0.25)


@pytest.mark.flaky(reruns=2, reruns_delay=1)  # store race: the mock worker and the server open a new run.db at once; "pragma journal_mode=wal" can raise "database is locked" on a busy runner
def test_adding_a_phone_during_an_open_run_adds_its_slot_as_a_person(srv):
    run = console.live_start({"item": {"sku": "TMT-12-FE500D"}, "suppliers": {"S01": "sim", "S10": "human"}})["run_id"]
    _wait_live(run)
    body = _j(_req(srv + "/api/wa/phones", {"name": "Asha", "number": NUM, "slot": "S03"})[1])
    assert body["joined"]["run"] == run and "Added S03" in body["joined"]["text"]
    c = sqlite3.connect(console.live_db(run))
    try:
        kind, b = c.execute("select kind, body from owner_actions order by id desc limit 1").fetchone()
    finally:
        c.close()
    assert kind == "add_supplier" and json.loads(b) == {"supplier_id": "S03", "mode": "human"}


def test_a_new_run_takes_mapped_slots_as_people(srv, tmp_path, monkeypatch):
    monkeypatch.setenv("MOLBHAV_WA_ENABLED", "1")
    m = MockWhatsApp()
    wa.use(WhatsAppCloud(WaSettings(m.phone_number_id, m.token, m.app_secret, "v", {"S03": "919876543210"},
                                    media_dir=tmp_path / "m"), m.client()))
    req = wa.as_human({"item": {"sku": "TMT-12-FE500D"}, "suppliers": {"S01": "sim", "S03": "sim"}})
    assert req["suppliers"] == {"S01": "sim", "S03": "human"}
    assert wa.as_human({"item": {}})["item"] == {} and "suppliers" not in wa.as_human({"item": {}})
    wa.use(None)
    monkeypatch.delenv("MOLBHAV_WA_ENABLED")
    assert wa.as_human({"suppliers": {"S03": "sim"}}) == {"suppliers": {"S03": "sim"}}  # bridge off: untouched


def test_the_console_panel_keeps_the_password_in_memory_only():
    page = (ROOT / "src/molbhav/ui/static/console.html").read_text()
    assert "if(CFG.wa&&CFG.wa.admin)groups.push(waPhones())" in page and "'x-molbhav-admin':WAPW" in page
    assert "localStorage.setItem('wa" not in page and "sessionStorage" not in page
    assert "Meta, not Molbhav, limits its free test number" in page and "num.value=''" in page
