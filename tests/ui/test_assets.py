"""FH54: the vendored fonts are served by the console server, passed by the public guard and copied by export."""

import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from molbhav.ui import assets, console, fixture
from molbhav.ui.public import Limiter, make_guard
from molbhav.ui.server import make_handler

FAKE = b"wOF2" + b"\0" * 60


@pytest.fixture
def fonts(tmp_path, monkeypatch):
    d = tmp_path / "fonts"
    d.mkdir()
    (d / "Anek-Latin-600.woff2").write_bytes(FAKE)
    (d / "secret.txt").write_text("not a font")
    monkeypatch.setattr(assets, "FONTS", d)
    return d


def _get(url):
    try:
        r = urllib.request.urlopen(url, timeout=10)
        return r.status, r.headers, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read()


def test_only_well_formed_font_names_are_assets():
    assert assets.is_asset("/static/molbhav.css")
    assert assets.is_asset("/static/fonts/Inter-Var.woff2")
    for bad in ("/static/fonts/../molbhav.css", "/static/fonts/a/b.woff2", "/static/fonts/.woff2",
                "/static/fonts/x.ttf", "/static/fonts/..woff2", "/static/fonts/x.woff2?", "/static/console.html"):
        assert not assets.is_asset(bad), bad


def test_load_serves_a_font_and_refuses_what_is_missing(fonts):
    body, ctype, cache = assets.load("/static/fonts/Anek-Latin-600.woff2")
    assert body == FAKE and ctype == "font/woff2" and "max-age" in cache
    assert assets.load("/static/fonts/Missing.woff2") is None
    assert assets.load("/static/fonts/secret.txt") is None
    assert assets.load("/static/molbhav.css")[1].startswith("text/css")
    assert [f.name for f in assets.fonts()] == ["Anek-Latin-600.woff2"]


@pytest.fixture
def servers(tmp_path, fonts):
    db = tmp_path / "f.db"
    fixture.build(db)
    up = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(db, fixture.BUYER, fixture.CATALOGUE, console.ROOT,
                                                            "fixture-run"))
    threading.Thread(target=up.serve_forever, daemon=True).start()
    g = ThreadingHTTPServer(("127.0.0.1", 0), make_guard("fixture-run", "sekret", ("127.0.0.1", up.server_port),
                                                         limiter=Limiter(400, 100)))
    threading.Thread(target=g.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{up.server_port}", f"http://127.0.0.1:{g.server_port}"
    g.shutdown()
    up.shutdown()


def test_console_server_and_public_guard_serve_fonts_without_a_code(servers):
    for base in servers:
        code, hdrs, body = _get(base + "/static/fonts/Anek-Latin-600.woff2")
        assert code == 200 and body == FAKE and hdrs["content-type"] == "font/woff2", base
        assert _get(base + "/static/fonts/Missing.woff2")[0] == 404, base
        assert _get(base + "/static/fonts/secret.txt")[0] == 404, base
        code, hdrs, _ = _get(base + "/static/molbhav.css")
        assert code == 200 and hdrs["content-type"].startswith("text/css"), base


def test_export_copies_fonts_next_to_the_stylesheet(fonts, tmp_path):
    from molbhav.ui import export

    runs = tmp_path / "results" / "run-a" / "scn"
    runs.mkdir(parents=True)
    fixture.build(runs / "run.db")
    out = tmp_path / "site"
    export.export(out, runs=[tmp_path / "results" / "run-a"], root=tmp_path,
                  buyer=fixture.BUYER, catalogue=fixture.CATALOGUE)
    assert (out / "molbhav.css").exists()
    assert sorted(p.name for p in (out / "fonts").iterdir()) == ["Anek-Latin-600.woff2"]  # fonts only, not secret.txt
    assert (out / "fonts" / "Anek-Latin-600.woff2").read_bytes() == FAKE
