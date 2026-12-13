import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from molbhav.ui import console, fixture
from molbhav.ui.public import Limiter, make_guard
from molbhav.ui.server import make_handler

ROOT = console.ROOT


@pytest.fixture
def guard(tmp_path, monkeypatch):
    monkeypatch.setenv("MOLBHAV_LIVE_DIR", str(tmp_path / "live"))
    monkeypatch.setattr(console, "_agent_live", lambda: None)
    db = tmp_path / "f.db"
    fixture.build(db)
    up = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(db, fixture.BUYER, fixture.CATALOGUE, ROOT, "fixture-run"))
    threading.Thread(target=up.serve_forever, daemon=True).start()
    run = "live-pub-test"
    (tmp_path / "live" / run).mkdir(parents=True)
    (tmp_path / "live" / run / "request.json").write_text(json.dumps({"item": {"sku": "TMT-12-FE500D"},
                                                                         "suppliers": {"S01": "human"}}))
    g = ThreadingHTTPServer(("127.0.0.1", 0), make_guard(run, "sekret", ("127.0.0.1", up.server_port), Limiter(8, 2)))
    threading.Thread(target=g.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{g.server_port}", run
    g.shutdown()
    up.shutdown()


def _code(url, body=None, cookie=None):
    req = urllib.request.Request(url, json.dumps(body).encode() if body is not None else None,
                                 method="POST" if body is not None else "GET")
    if cookie:
        req.add_header("Cookie", cookie)
    try:
        r = urllib.request.urlopen(req)
        return r.status, r.headers.get("set-cookie")
    except urllib.error.HTTPError as e:
        return e.code, None


def test_guard_passes_only_the_supplier_side_of_one_run(guard):
    base, run = guard
    assert _code(f"{base}/judge?run={run}")[0] == 403  # no token
    st, ck = _code(f"{base}/judge?run={run}&t=sekret")
    assert st == 200 and "HttpOnly" in ck
    cookie = ck.split(";")[0]
    assert _code(f"{base}/api/judge/personas?run={run}", cookie=cookie)[0] == 200  # the page's own calls
    assert _code(f"{base}/console?t=sekret")[0] == 404  # the owner's side never passes
    assert _code(f"{base}/api/console/settings?t=sekret")[0] == 404
    assert _code(f"{base}/api/judge/reset", {}, cookie=cookie)[0] == 404
    assert _code(f"{base}/supplier?run=other&supplier=S01", cookie=cookie)[0] == 403  # another negotiation
    assert _code(f"{base}/media?path=/etc/passwd", cookie=cookie)[0] == 403


def test_guard_rate_limits_writes_and_reads(guard):
    base, run = guard
    cookie = "molbhav_t=sekret"
    codes = [_code(f"{base}/api/supplier/say", {"run": run, "supplier": "S01", "text": "hi"}, cookie=cookie)[0]
             for _ in range(3)]
    assert codes[-1] == 429  # two writes a minute in this test
    reads = [_code(f"{base}/supplier?run={run}&supplier=S01", cookie=cookie)[0] for _ in range(8)]
    assert 429 in reads  # eight requests per 10 s, three already used


def test_limiter_windows_slide():
    lim = Limiter(rate=2, posts=1)
    assert lim.allow("a", False, 0.0) == 0 and lim.allow("a", True, 1.0) == 0
    assert lim.allow("a", False, 2.0) > 0  # third request inside 10 s
    assert lim.allow("a", False, 11.5) == 0  # the window slid
    assert lim.allow("a", True, 12.0) > 0  # one write a minute
    assert lim.allow("b", False, 2.0) == 0  # per client
