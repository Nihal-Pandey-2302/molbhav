"""A UI approval releases the held accept message; a rejection keeps it unsent. Runs the agent's
real runner (stub world) in ask mode while the screen's HTTP API makes the decision."""

import json
import threading
import time
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from molbhav.negotiate.draft import TemplateDrafter
from molbhav.negotiate.run import run_scenario
from molbhav.negotiate.stubs import StubIntake, StubMatcher, stub_world
from molbhav.store import Store
from molbhav.ui import fixture
from molbhav.ui.server import make_handler


def _post(url, body):
    req = urllib.request.Request(url, json.dumps(body).encode(), method="POST")
    return json.loads(urllib.request.urlopen(req).read())


def _drive(tmp_path, decision):
    out = tmp_path / "o"
    out.mkdir()
    result = {}

    def agent():
        world, req, sims = stub_world()
        reg = {}
        for s in sims.values():
            s.registry = reg
        st = Store(out / "run.db", "g")
        result["r"] = run_scenario("stub", world, req, sims, StubIntake(reg), StubMatcher(),
                                   TemplateDrafter(), out, "g", approve="ask", store=st,
                                   approval_timeout_s=20)

    t = threading.Thread(target=agent)
    t.start()
    srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(
        out / "run.db", fixture.BUYER, fixture.CATALOGUE, tmp_path, "g"))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_port}"
    try:
        card = None
        for _ in range(100):  # wait until the owner's inbox shows the PO waiting
            time.sleep(0.2)
            v = json.loads(urllib.request.urlopen(f"{base}/api/view?run=g").read())
            card = next((i for i in v.get("inbox", []) if i["kind"] == "po"
                         and i["status"] == "awaiting_approval"), None)
            if card:
                break
        assert card, "PO never appeared in the owner's inbox"
        assert card["message"]  # the held accept message is shown with the PO
        assert _post(f"{base}/api/decide", {"run": "g", "ref": card["ref"], "kind": "po",
                                            "decision": decision})["ok"]
        t.join(30)
        assert not t.is_alive()
    finally:
        srv.shutdown()
    return result["r"], Store(out / "run.db", "g"), out


def _accept_rows(store):
    return [(o["status"], json.loads(o["body"])) for o in store.rows("outbound")
            if '"purpose": "accept"' in o["body"]]


def test_ui_approve_releases_the_held_message(tmp_path):
    r, store, out = _drive(tmp_path, "approve")
    rows = _accept_rows(store)
    assert r.deal and ("sent", rows[-1][1]) in rows
    assert rows[-1][1]["sent"] is True and rows[-1][1]["approved_by"] == "human"
    assert json.loads((out / "po.json").read_text())["status"] == "approved"


def test_ui_reject_keeps_it_unsent(tmp_path):
    r, store, out = _drive(tmp_path, "reject")
    rows = _accept_rows(store)
    assert not r.deal
    assert all(status != "sent" for status, _ in rows) and rows[-1][0] == "rejected"
    assert all(body["sent"] is False for _, body in rows)
    assert json.loads((out / "po.json").read_text())["status"] == "rejected"


@pytest.mark.parametrize("decision", ["maybe", ""])
def test_ui_refuses_other_decisions(tmp_path, decision):
    from molbhav.ui import data

    c = data.connect(tmp_path / "x.db")
    with pytest.raises(ValueError, match="approve or reject"):
        data.decide(c, "g", "ref", "po", decision, "now")
