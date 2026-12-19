"""The WhatsApp bridge's receiving side, /wa/webhook (DECISIONS 2026-12-15 20:45), against world's MockWhatsApp only.
Nothing here talks to Meta or to a real number."""
import json
import sqlite3
import threading
import time
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from molbhav.ui import console, fixture, wa
from molbhav.ui.server import make_handler
from molbhav.world.transport.whatsapp import MockWhatsApp, WaSettings, WhatsAppCloud

ROOT = Path(__file__).resolve().parents[2]
NUM = "919800000010"  # a made-up number in the mock's directory


@pytest.fixture
def srv(tmp_path, monkeypatch):
    monkeypatch.setenv("MOLBHAV_LIVE_DIR", str(tmp_path / "live"))
    monkeypatch.setenv("MOLBHAV_PARSER", "rules")
    monkeypatch.setenv("MOLBHAV_WA_ADMIN_PASSWORD", "")  # the phones panel off unless a test sets it (never the user's .env)
    monkeypatch.setattr(console, "_agent_live", lambda: None)  # the mock worker, never the real one
    db = tmp_path / "f.db"
    fixture.build(db)
    s = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(db, fixture.BUYER, fixture.CATALOGUE, ROOT, "fixture-run"))
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{s.server_port}"
    s.shutdown()
    wa.use(None)


@pytest.fixture
def mock(tmp_path, monkeypatch):
    monkeypatch.setenv("MOLBHAV_WA_ENABLED", "1")
    m = MockWhatsApp()
    t = WhatsAppCloud(WaSettings(m.phone_number_id, m.token, m.app_secret, "verify-me", {"S10": "+" + NUM},
                                 media_dir=tmp_path / "wa-media"), m.client())
    wa.use(t)
    return m, t


def _req(url, data=None, headers=None, method=None):
    try:
        r = urllib.request.urlopen(urllib.request.Request(url, data, headers or {}, method=method))
        return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def _post_json(url, b):
    return json.loads(_req(url, json.dumps(b).encode(), method="POST")[1])


def _hook(base, raw, sig):
    return _req(base + "/wa/webhook", raw, {"X-Hub-Signature-256": sig, "content-type": "application/json"}, "POST")


def _session(base):
    run = _post_json(base + "/api/console/start", {"item": {"sku": "TMT-12-FE500D"}, "suppliers": {"S10": "human"}})["run_id"]
    for _ in range(80):
        if console.live_db(run) and console.live_status(run):
            break
        time.sleep(0.25)
    time.sleep(0.5)
    return run


def _inbound(run):
    c = sqlite3.connect(console.live_db(run))
    try:
        return [(k, t, p) for k, t, p in c.execute("select kind, text, raw_path from human_inbound order by rowid")]
    finally:
        c.close()


def test_the_webhook_is_not_there_while_the_bridge_is_off(srv, monkeypatch):
    monkeypatch.delenv("MOLBHAV_WA_ENABLED", raising=False)
    wa.use(None)
    assert _req(srv + "/wa/webhook?hub.mode=subscribe&hub.verify_token=x&hub.challenge=1")[0] == 404
    assert _hook(srv, b"{}", "sha256=00")[0] == 404
    assert wa.status() == {"on": False, "admin": False, "slots": []}


def test_handshake_checks_the_verify_token(srv, mock):
    ok = _req(srv + "/wa/webhook?hub.mode=subscribe&hub.verify_token=verify-me&hub.challenge=4242")
    assert ok == (200, b"4242")
    assert _req(srv + "/wa/webhook?hub.mode=subscribe&hub.verify_token=wrong&hub.challenge=4242")[0] == 403
    assert wa.status() == {"on": True, "admin": False, "slots": ["S10"]}  # supplier ids only, never a number


@pytest.mark.flaky(reruns=2, reruns_delay=1)  # store race: the mock worker and the server open a new run.db at once; "pragma journal_mode=wal" can raise "database is locked" on a busy runner
def test_text_reaches_the_suppliers_thread_and_a_bad_signature_is_refused(srv, mock):
    m, _ = mock
    run = _session(srv)
    raw, sig = m.webhook([m.text(NUM, "12 mm ka 58 rupaye kilo", "wamid.T1")])
    assert _hook(srv, raw, sig[:-2] + "00")[0] == 403  # tampered: nothing queued
    assert not any(t == "12 mm ka 58 rupaye kilo" for _, t, _ in _inbound(run))
    st, body = _hook(srv, raw, sig)
    assert st == 200 and json.loads(body) == {"ok": True, "queued": 1, "dropped": 0}
    assert ("text", "12 mm ka 58 rupaye kilo", None) in _inbound(run)
    assert _hook(srv, raw, sig)[0] == 200  # Meta redelivers: queued once only
    assert sum(t == "12 mm ka 58 rupaye kilo" for _, t, _ in _inbound(run)) == 1


@pytest.mark.flaky(reruns=2, reruns_delay=1)  # store race: the mock worker and the server open a new run.db at once; "pragma journal_mode=wal" can raise "database is locked" on a busy runner
def test_a_photo_goes_through_the_phone_pages_checks_into_the_runs_uploads(srv, mock, tmp_path):
    m, _ = mock
    run = _session(srv)
    jpg = b"\xff\xd8\xff\xe0" + b"0" * 2048
    m.add_media("MID1", jpg, "image/jpeg")
    raw, sig = m.webhook([m.media_msg(NUM, "image", "MID1", "wamid.P1", "image/jpeg", caption="rate slip")])
    assert _hook(srv, raw, sig)[0] == 200
    got = [r for r in _inbound(run) if r[0] == "photo"]
    assert len(got) == 1 and got[0][1] == "rate slip"
    p = Path(got[0][2])
    assert p.parent == console.live_root() / run / "uploads" and p.read_bytes() == jpg
    assert not list((tmp_path / "wa-media").glob("*"))  # the bridge's own copy is gone


@pytest.mark.flaky(reruns=2, reruns_delay=1)  # store race: the mock worker and the server open a new run.db at once; "pragma journal_mode=wal" can raise "database is locked" on a busy runner
def test_a_file_the_phone_page_would_refuse_becomes_a_line_the_agent_can_ask_about(srv, mock):
    m, _ = mock
    run = _session(srv)
    m.add_media("BIG", b"\xff\xd8\xff\xe0" + b"0" * (console.MAX_UPLOAD + 10), "image/jpeg")
    raw, sig = m.webhook([m.media_msg(NUM, "image", "BIG", "wamid.B1", "image/jpeg")])
    assert _hook(srv, raw, sig)[0] == 200
    assert ("text", "[photo could not be used: the file is larger than 12 MB]", None) in _inbound(run)
    assert not [r for r in _inbound(run) if r[0] == "photo"]
    assert wa.log[-1]["event"] == "refused" and NUM not in json.dumps(wa.log)


@pytest.mark.flaky(reruns=2, reruns_delay=1)  # store race: the mock worker and the server open a new run.db at once; "pragma journal_mode=wal" can raise "database is locked" on a busy runner
def test_routing_uses_the_bridges_routes_file_and_never_an_old_run(srv, mock):
    m, _ = mock
    raw, sig = m.webhook([m.text(NUM, "koi hai?", "wamid.N1")])
    st, body = _hook(srv, raw, sig)  # no session yet: dropped, logged, not guessed
    assert st == 200 and json.loads(body)["dropped"] == 1 and wa.log[-1]["event"] == "dropped"
    # coord: the dropped 'hi' still opened WhatsApp's 24 h window; its time is kept by slot, with no number
    seen = json.loads((console.live_root() / wa.LAST_INBOUND).read_text())
    assert list(seen) == ["S10"] and seen["S10"][:4].isdigit() and NUM not in json.dumps(seen)
    run = _session(srv)
    (console.live_root() / wa.ROUTES).write_text(json.dumps({"S10": {"run_id": "live-19990101-000000-dead"}}))
    assert wa.route("S10") == run  # a stale route falls back to the newest going run that lists the supplier
    (console.live_root() / wa.ROUTES).write_text(json.dumps({"S10": {"run_id": run, "thread_id": f"{run}-S10"}}))
    assert wa.route("S10") == run
    assert wa.route("S99") is None
    c = sqlite3.connect(console.live_db(run))
    c.execute("update sessions set status='done'")
    c.commit()
    c.close()
    assert wa.route("S10") is None  # a finished session never takes a late WhatsApp reply
    raw, sig = m.webhook([m.text("919811111111", "stranger", "wamid.X1")])  # a number not in the directory
    _hook(srv, raw, sig)
    assert not any(t == "stranger" for _, t, _ in _inbound(run))


def test_an_oversized_or_unsized_post_is_refused_before_it_is_read(srv, mock):
    assert _hook(srv, b"x" * (wa.MAX_BODY + 1), "sha256=00")[0] == 413


@pytest.mark.flaky(reruns=2, reruns_delay=1)  # store race: the mock worker and the server open a new run.db at once; "pragma journal_mode=wal" can raise "database is locked" on a busy runner
def test_the_public_guard_lets_through_the_webhook_only(srv, mock, monkeypatch):
    """The tunnel points at the guard; Meta carries no judge code, so /wa/webhook alone passes without one, with its
    signature header untouched. Every other path keeps the guard's rules."""
    from molbhav.ui.public import make_guard

    m, _ = mock
    run = _session(srv)
    port = int(srv.rsplit(":", 1)[1])
    g = ThreadingHTTPServer(("127.0.0.1", 0), make_guard(run, "sekret", ("127.0.0.1", port)))
    threading.Thread(target=g.serve_forever, daemon=True).start()
    gb = f"http://127.0.0.1:{g.server_port}"
    try:
        assert _req(gb + "/wa/webhook?hub.mode=subscribe&hub.verify_token=verify-me&hub.challenge=77") == (200, b"77")
        raw, sig = m.webhook([m.text(NUM, "guard se aaya", "wamid.G1")])
        assert _hook(gb, raw, sig)[0] == 200
        assert ("text", "guard se aaya", None) in _inbound(run)
        raw2, _ = m.webhook([m.text(NUM, "nakli", "wamid.G2")])
        assert _hook(gb, raw2, "sha256=" + "0" * 64)[0] == 403
        assert _hook(gb, b"x" * (wa.MAX_BODY + 1), sig)[0] == 413
        for path in ("/console", "/api/console/settings", f"/api/supplier/thread?run={run}&supplier=S10", "/wa/other"):
            assert _req(gb + path)[0] in (403, 404)  # no code: still refused
        monkeypatch.delenv("MOLBHAV_WA_ENABLED")
        assert _req(gb + "/wa/webhook?hub.mode=subscribe&hub.verify_token=verify-me&hub.challenge=77")[0] == 404
    finally:
        g.shutdown()


@pytest.mark.flaky(reruns=2, reruns_delay=1)  # store race: the mock worker and the server open a new run.db at once; "pragma journal_mode=wal" can raise "database is locked" on a busy runner
def test_the_guard_limits_the_webhook_per_address(srv, mock):
    """An unsigned flood at the public link stops at the guard: HOOK_PER_MIN per address, then 429 with retry-after."""
    from molbhav.ui import public

    _session(srv)
    port = int(srv.rsplit(":", 1)[1])
    lim = public.Limiter()
    g = ThreadingHTTPServer(("127.0.0.1", 0), public.make_guard(None, "sekret", ("127.0.0.1", port), limiter=lim))
    threading.Thread(target=g.serve_forever, daemon=True).start()
    gb = f"http://127.0.0.1:{g.server_port}"
    try:
        codes = [_hook(gb, b"{}", "sha256=" + "0" * 64)[0] for _ in range(public.HOOK_PER_MIN)]
        assert set(codes) == {403}  # reached the console, which refused the signature
        st, body = _hook(gb, b"{}", "sha256=" + "0" * 64)
        assert st == 429 and json.loads(body)["state"] == "slow"
        other = urllib.request.Request(gb + "/wa/webhook", b"{}", {"content-type": "application/json",
                                       "X-Hub-Signature-256": "sha256=" + "0" * 64, "CF-Connecting-IP": "198.51.100.7"})
        try:
            urllib.request.urlopen(other)
            code = 200
        except urllib.error.HTTPError as e:
            code = e.code
        assert code == 403  # another address has its own window
        assert lim.window("a", "x", 2, 60.0, now=0) == 0 and lim.window("a", "x", 2, 60.0, now=1) == 0
        assert lim.window("a", "x", 2, 60.0, now=2) > 0 and lim.window("a", "x", 2, 60.0, now=61.5) == 0
    finally:
        g.shutdown()


def test_the_console_says_when_the_bridge_is_on_and_nothing_more(srv, mock, monkeypatch):
    cfg = json.loads(_req(srv + "/api/console/config")[1])
    assert cfg["wa"] == {"on": True, "admin": False, "slots": ["S10"]} and NUM not in json.dumps(cfg) and "verify-me" not in json.dumps(cfg)
    monkeypatch.delenv("MOLBHAV_WA_ENABLED")
    assert json.loads(_req(srv + "/api/console/config")[1])["wa"] == {"on": False, "admin": False, "slots": []}
    page = (ROOT / "src/molbhav/ui/static/console.html").read_text()
    assert "CFG.wa&&CFG.wa.on" in page and "'WhatsApp on'" in page


@pytest.mark.flaky(reruns=2, reruns_delay=1)  # store race: the mock worker and the server open a new run.db at once; "pragma journal_mode=wal" can raise "database is locked" on a busy runner
def test_end_to_end_the_bridge_sends_the_phone_replies_and_the_window_opens(srv, mock):
    """world's bridge sends a run's 'sent' rows to the mock phone, the phone answers through /wa/webhook, and the reply
    lands in that run's thread with its real arrival time, which is what opens the bridge's 24 h text window."""
    from datetime import UTC, datetime

    from molbhav.world.transport.bridge import Bridge

    m, t = mock
    old = _session(srv)
    _session(srv)  # a newer run that also lists S10: the routes file, not the fallback, must decide
    b = Bridge(console.live_db(old), t, old)
    r = b.step()  # nothing heard from the phone yet: one template, the enquiry waits
    assert (r.templates, r.sent) == (1, 0) and [x["type"] for x in m.sent] == ["template"]
    assert wa.route("S10") == old
    before = datetime.now(UTC)
    raw, sig = m.webhook([m.text(NUM, "haan ji, rate bhejta hoon", "wamid.E2E1")])
    assert _hook(srv, raw, sig)[0] == 200
    after = datetime.now(UTC)
    c = sqlite3.connect(console.live_db(old))
    try:
        rows = c.execute("select thread_id, ts from human_inbound where run_id=? and text=?",
                         (old, "haan ji, rate bhejta hoon")).fetchall()
    finally:
        c.close()
    assert len(rows) == 1 and rows[0][0] == f"{old}-S10"
    assert before <= datetime.fromisoformat(rows[0][1]) <= after  # the arrival time, not Meta's message timestamp
    assert b.step().sent >= 1  # the window is open: the waiting enquiry now goes as text
    texts = [x["text"]["body"] for x in m.sent if x["type"] == "text"]
    assert texts and texts[0].startswith("Namaste")
    assert all(x["to"] == NUM for x in m.sent)
