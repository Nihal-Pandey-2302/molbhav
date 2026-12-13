"""The judges' QR and link only ever show a public URL the owner set (MOLBHAV_PUBLIC_URL), never a local address."""

import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from molbhav.ui import console, fixture
from molbhav.ui.server import make_handler

STATIC = Path(console.__file__).parent / "static"


@pytest.mark.parametrize("base", ["", "http://127.0.0.1:8765", "http://localhost:8765", "http://192.168.1.7:8765",
                                  "http://10.0.0.4", "http://[::1]:8765", "http://nihal-laptop:8765",
                                  "http://box.local", "ftp://molbhav.example.com"])
def test_no_link_without_a_public_url(base):
    assert console.judge_link("r1", base) is None


def test_public_link_keeps_token_and_pins_run():
    assert console.judge_link("r1", "https://abc.trycloudflare.com/?t=tok") == \
        "https://abc.trycloudflare.com/judge?t=tok&run=r1"
    assert console.judge_link("r 2", "https://x.example.com/molbhav/") == "https://x.example.com/molbhav/judge?run=r+2"


def test_no_qr_for_a_local_address():
    for u in ("http://127.0.0.1:8765/judge?run=r", "http://192.168.0.3/judge"):
        with pytest.raises(ValueError):
            console.qr_svg(u)
    assert b"<svg" in console.qr_svg("https://abc.trycloudflare.com/judge")


def _serve(tmp_path):
    db = tmp_path / "m.db"
    run = fixture.build(db)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(
        db, fixture.BUYER, fixture.CATALOGUE, tmp_path, run, (tmp_path / "media",)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_port}"


@pytest.mark.parametrize("public", [None, "https://abc.trycloudflare.com/?t=tok"])
def test_link_endpoint_both_modes(tmp_path, monkeypatch, public):
    if public:
        monkeypatch.setenv("MOLBHAV_PUBLIC_URL", public)
    else:
        monkeypatch.delenv("MOLBHAV_PUBLIC_URL", raising=False)
    srv, base = _serve(tmp_path)
    try:
        got = json.loads(urllib.request.urlopen(f"{base}/api/judge/link?run=r9").read())["url"]
        assert got == ("https://abc.trycloudflare.com/judge?t=tok&run=r9" if public else None)
        with pytest.raises(urllib.error.HTTPError):  # the page's own origin can't be smuggled into a QR
            urllib.request.urlopen(f"{base}/api/qr?text=" + urllib.request.quote(f"{base}/judge?run=r9"))
    finally:
        srv.shutdown()


def test_pages_build_no_local_link():
    """try.html and the console panel take the link from /api/judge/link only, and say it is shared in the call."""
    t = (STATIC / "try.html").read_text()
    c = (STATIC / "console.html").read_text()
    for page in (t, c):
        assert "location.origin+'/judge" not in page and "/api/judge/link" in page
        assert "share the link in the call" in page
    assert "--lan" not in t and "--host 0.0.0.0" not in c
