"""The livestream's stage view (DECISIONS 22:15): one negotiation full screen, read-only, served on the owner's side only."""

import re
import shutil
import subprocess
import threading
import urllib.request
from http.server import ThreadingHTTPServer

from molbhav.ui import console, fixture
from molbhav.ui.server import make_handler

ROOT = console.ROOT
PAGE = (ROOT / "src/molbhav/ui/static/stage.html").read_text()
SCRIPT = PAGE.split("<script>", 1)[1].rsplit("</script>", 1)[0]
# everything the stage reads; all GETs on the owner's server, none of them changes anything
READS = {"/api/console/config", "/api/runs", "/api/view", "/api/console/session", "/api/console/events",
         "/api/console/siecard", "/api/console/sie", "/api/judge/link", "/api/console/replay", "/api/qr"}


def test_stage_is_served_on_the_owner_side(tmp_path, monkeypatch):
    monkeypatch.setenv("MOLBHAV_LIVE_DIR", str(tmp_path / "live"))
    db = tmp_path / "f.db"
    fixture.build(db)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(db, fixture.BUYER, fixture.CATALOGUE, ROOT, "fixture-run"))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        r = urllib.request.urlopen(f"http://127.0.0.1:{srv.server_port}/stage")
        assert r.status == 200 and "text/html" in r.headers["content-type"] and b"Landed cost per" in r.read()
    finally:
        srv.shutdown()


def test_stage_only_reads():
    assert not re.search(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write", SCRIPT)
    assert not re.search(r"method\s*:|POST|sendBeacon|XMLHttpRequest", SCRIPT)  # fetch with no options is a GET
    called = set(re.findall(r"api\('(/api/[a-z/]+)", SCRIPT)) | set(re.findall(r"src:'(/api/[a-z/]+)", SCRIPT))
    assert called and called <= READS, called - READS
    assert "/api/judge/link" in called and "/api/console/replay" in called  # the QR and plan B


def test_stage_does_no_arithmetic_on_money():
    # figures are the ledger's, formatted only; pc() turns a figure into a bar width, which is not money
    money = r"(landed\.total|quoted_ex_gst|\.total\b|saved_inr|target|walk)\s*[-+*/]\s*[\w(]"
    assert not re.search(money, SCRIPT), re.search(money, SCRIPT)
    assert "VIEW.saved.saved_inr" in SCRIPT  # shown only if the ledger exposes it


def test_stage_globals_do_not_shadow_the_window():
    # a classic script's top-level `function top` is a SyntaxError in a browser (window.top); this blanked the page once
    names = set(re.findall(r"^(?:async )?function (\w+)", SCRIPT, re.MULTILINE))
    names |= {n for decl in re.findall(r"^(?:let|const) ([^;]+)", SCRIPT, re.MULTILINE) for n in re.findall(r"(?:^|,)\s*(\w+)\s*=", decl)}
    clash = names & {"top", "parent", "self", "window", "name", "status", "length", "origin", "history", "location",
                     "event", "frames", "closed", "opener", "close", "open", "print", "stop", "focus", "blur", "find"}
    assert names and not clash, clash
    if shutil.which("node"):
        r = subprocess.run(["node", "--check", "-"], input=SCRIPT, text=True, capture_output=True, check=False)
        assert r.returncode == 0, r.stderr


def test_stage_is_designed_for_the_stream():
    assert "zoom" in SCRIPT and "1920" in PAGE  # one 1920x1080 frame, scaled to any screen
    assert "prefers-reduced-motion" in PAGE
    assert "Played by a person" in SCRIPT and "Lowest quoted rate" in SCRIPT
    # coord's review: an ignored instruction never shows its raw intent; only the waiting order's row says it waits
    assert "m.intent&&!m.flagged" in SCRIPT and "Instruction ignored" in SCRIPT
    assert "WAITING&&t.supplier_id===WAITING" in SCRIPT and "Offer agreed" in SCRIPT
    assert "answered from records" not in SCRIPT and ".filter(([k])=>k)" in SCRIPT  # no zero counts
    assert "coord/" not in PAGE and "CLAUDE.md" not in PAGE
