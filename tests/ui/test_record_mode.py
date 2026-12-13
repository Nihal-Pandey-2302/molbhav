"""Recording mode of the owner's screen (/?record=1, used for the demo video) must change nothing for the
normal screen or for the static replay."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from molbhav.ui import export, fixture
from molbhav.ui.server import make_handler

ROOT = Path(__file__).resolve().parents[2]
INDEX = (ROOT / "src" / "molbhav" / "ui" / "static" / "index.html").read_text()


def test_every_recording_rule_is_scoped_under_html_rec():
    css = INDEX.split("<style>")[1].split("</style>")[0]
    rec = re.sub(r"/\*.*?\*/", "", css[css.index("/* Recording mode"):], flags=re.DOTALL)
    selectors = [one.strip() for group in re.findall(r"([^{}]+)\{[^{}]*\}", rec) for one in group.split(",")]
    assert len(selectors) > 30
    assert [s for s in selectors if not s.startswith("html.rec")] == []
    # outside recording, the two elements that only recording uses are not displayed
    assert "#tabs,.vn{display:none}" in css
    # and nothing before the recording block mentions it
    assert "html.rec" not in css[:css.index("/* Recording mode")]


def test_recording_needs_the_flag_and_is_never_on_in_the_static_replay():
    assert "const REC=!STATIC&&new URLSearchParams(location.search).get('record')==='1';" in INDEX
    assert "if(REC){document.documentElement.classList.add('rec')" in INDEX
    # the only uses of REC: the class, the voice-note chip, the refresh timer, and the recorder's hooks
    assert len(re.findall(r"\bREC\b", INDEX)) == 5
    assert "if(!STATIC&&!REC)setInterval(load,2000);if(REC)recHooks()" in INDEX


def test_static_export_page_is_static(tmp_path):
    runs = tmp_path / "results" / "run-a" / "scn"
    runs.mkdir(parents=True)
    fixture.build(runs / "run.db")
    out = tmp_path / "site"
    export.export(out, runs=[tmp_path / "results" / "run-a"], root=tmp_path, buyer=fixture.BUYER, catalogue=fixture.CATALOGUE)
    page = (out / "index.html").read_text()
    assert "window.MOLBHAV_STATIC=" in page  # STATIC is set, so REC is false whatever the address says
    console_page = (Path(export.__file__).parent / "static" / "console.html").read_text()
    assert page.replace(page[page.index("<script>window.MOLBHAV_STATIC="):page.index("const $=")], "<script>\n") == \
        console_page.replace('href="/static/molbhav.css"', 'href="molbhav.css"')  # the console, switched to static


def test_server_sends_the_same_page_with_and_without_the_flag(tmp_path):
    db = tmp_path / "f.db"
    run = fixture.build(db)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(db, fixture.BUYER, fixture.CATALOGUE, tmp_path, run, ()))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_port}"
    try:
        assert urllib.request.urlopen(f"{base}/").read() == urllib.request.urlopen(f"{base}/?record=1").read()
    finally:
        srv.shutdown()


CHROME = shutil.which("google-chrome")
PROBE = """(()=>{const cs=e=>getComputedStyle(e);const shown=[...document.querySelectorAll('section')].filter(s=>cs(s).display!=='none');
let min=1e9;const w=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);let n;
while((n=w.nextNode())){const p=n.parentElement;if(!n.nodeValue.trim()||!p.getClientRects().length||p.closest('script,style,select'))continue;
 min=Math.min(min,parseFloat(cs(p).fontSize))}
return {rec:document.documentElement.classList.contains('rec'),sections:shown.length,tabs:cs(document.getElementById('tabs')).display,
 body:cs(document.body).fontSize,pad:cs(document.body).paddingTop,min,select:cs(document.getElementById('run')).display,
 threads:document.querySelectorAll('.thread').length}})()"""


@pytest.mark.integration
@pytest.mark.skipif(not CHROME, reason="needs google-chrome")
def test_in_a_browser_only_the_flag_changes_the_layout(tmp_path):
    sys.path.insert(0, str(ROOT / "demo"))
    from record_all import Cdp, wait_for  # the recorder's own small CDP client

    db = tmp_path / "f.db"
    run = fixture.build(db)
    fixture.media(db)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(db, fixture.BUYER, fixture.CATALOGUE, tmp_path, run, (tmp_path / "media",)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_port}"
    port = 9400 + int(time.time()) % 400
    chrome = subprocess.Popen([CHROME, "--headless=new", "--no-sandbox", "--disable-gpu", f"--remote-debugging-port={port}",
                               f"--user-data-dir={tmp_path / 'prof'}", "--window-size=1280,720", "about:blank"],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        page = wait_for(lambda: next(t for t in json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/json"))
                                     if t["type"] == "page"), "the browser")
        cdp = Cdp(page["webSocketDebuggerUrl"])
        cdp.call("Page.enable")

        def look(url: str) -> dict:
            cdp.call("Page.navigate", url=url)
            wait_for(lambda: cdp.ev("document.readyState==='complete'&&document.querySelectorAll('.thread').length>0"), url)
            return cdp.ev(PROBE)

        normal, flagged = look(f"{base}/"), look(f"{base}/?record=1")
        assert normal == {"rec": False, "sections": 3, "tabs": "none", "body": "14px", "pad": "0px", "min": normal["min"],
                          "select": normal["select"], "threads": 3}
        assert normal["select"] != "none" and normal["min"] < 15  # the normal screen keeps its dense layout
        assert flagged["rec"] and flagged["sections"] == 1 and flagged["tabs"] == "flex" and flagged["select"] == "none"
        assert flagged["body"] == "17px" and flagged["min"] >= 15  # recording: one pane, no type under 15 px
        assert look(f"{base}/?record=0") == normal
    finally:
        chrome.terminate()
        srv.shutdown()
