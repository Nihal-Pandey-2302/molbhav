"""Offline end-to-end checks built from real rehearsal runs (coord, 14 Dec): the run's own run.db, replayed through the
console server, with Approve driven over HTTP. No worker, no SIE, no model: the agent's records as they stood.

The 19:16 rehearsal on agent FA51-55: the agent raised po1 at 58,600/tonne with its version and accept, the supplier
repeated the same rate as a new quote line, and the console's pre-FA51 check called po1 'Price changed', hid Approve,
and the storyboard ran out its 15 minutes. These tests keep that from coming back.
"""
from __future__ import annotations

import gzip
import json
import shutil
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from molbhav.ui import fixture
from molbhav.ui.server import make_handler

DATA = Path(__file__).parent / "data"
STORY = ("rehearsal-20261214-1916", "live-20261214-134708-684c")


def _serve(tmp_path, monkeypatch, name, run):
    monkeypatch.setenv("MOLBHAV_LIVE_DIR", str(tmp_path))
    d = tmp_path / run
    d.mkdir()
    (d / "run.db").write_bytes(gzip.decompress((DATA / name / "run.db.gz").read_bytes()))
    shutil.copy(DATA / name / "request.json", d / "request.json")
    srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(tmp_path / "none.db", fixture.BUYER, fixture.CATALOGUE,
                                                              Path(__file__).parents[2], run))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_port}"


def _get(url):
    return json.loads(urllib.request.urlopen(url, timeout=10).read())


def _post(url, body):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    try:
        return json.loads(urllib.request.urlopen(req, timeout=10).read())
    except urllib.error.HTTPError as e:
        return json.loads(e.read())


def _shows_approve(card: dict, inbox: list[dict]) -> bool:
    """console.html's own rule for an Approve button (the `pend` filter and the card's branches)."""
    replaced = bool(card.get("superseded") and card["superseded"].get("po_id")
                    and any(j["ref"] == card["superseded"]["po_id"] for j in inbox))
    return (card["status"] == "awaiting_approval" and not card.get("decision") and not card.get("blocked")
            and not replaced and not card.get("superseded") and card.get("accept_matches") is not False)


def test_the_1916_storyboard_order_can_be_approved_and_shows_the_accept_it_sends(tmp_path, monkeypatch):
    name, run = STORY
    srv, base = _serve(tmp_path, monkeypatch, name, run)
    try:
        v = _get(f"{base}/api/view?run={run}")
        card = next(i for i in v["inbox"] if i["kind"] == "po" and i["ref"] == f"{run}-po1")
        assert _shows_approve(card, v["inbox"]), {k: card.get(k) for k in ("status", "decision", "superseded",
                                                                           "blocked", "accept_matches")}
        assert card["accept_matches"] is True and card["accept"]["rate"] == 58600
        assert card["shown"][0]["rate"] == 58600 and card["shown"][0]["rate_unit"] == "tonne"
        r = _post(f"{base}/api/decide", {"run": run, "ref": card["ref"], "kind": "po", "decision": "approve"})
        assert r == {"ok": True}
        after = next(i for i in _get(f"{base}/api/view?run={run}")["inbox"] if i["ref"] == card["ref"])
        assert after["decision"] == "approve"
        assert after["message"] and "58,600" in after["message"]  # the accept the agent sends on this approval
        # a second tab that now rejects is told what stands
        r = _post(f"{base}/api/decide", {"run": run, "ref": card["ref"], "kind": "po", "decision": "reject"})
        assert r["ok"] is False and r["decision"] == "approve" and r["error"].startswith("Already approved at")
    finally:
        srv.shutdown()


@pytest.mark.parametrize("ref", ["po2", "po3"])
def test_the_1916_run_refuses_an_order_never_raised(tmp_path, monkeypatch, ref):
    name, run = STORY
    srv, base = _serve(tmp_path, monkeypatch, name, run)
    try:
        r = _post(f"{base}/api/decide", {"run": run, "ref": f"{run}-{ref}", "kind": "po", "decision": "approve"})
        assert r["ok"] is False and "has been shown" in r["error"]
    finally:
        srv.shutdown()
