import json
import threading
import time
import urllib.error
import urllib.request
from datetime import date
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from molbhav.ui import console, fixture
from molbhav.ui.server import make_handler

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def srv(tmp_path, monkeypatch):
    monkeypatch.setenv("MOLBHAV_LIVE_DIR", str(tmp_path / "live"))
    db = tmp_path / "f.db"
    fixture.build(db)
    s = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(db, fixture.BUYER, fixture.CATALOGUE, ROOT, "fixture-run"))
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{s.server_port}"
    s.shutdown()


def _get(u):
    return json.loads(urllib.request.urlopen(u).read())


def _post(u, b):
    try:
        return json.loads(urllib.request.urlopen(urllib.request.Request(u, json.dumps(b).encode(), method="POST")).read())
    except urllib.error.HTTPError as e:  # validation errors come back as 400 with a json body
        return json.loads(e.read())


def test_parse_matches_item_and_asks_when_unclear():
    cfg = console.config(ROOT / "world")
    p = console.parse_request("2 tonnes of 12 mm Fe500D TMT bars by 2026-12-18, delivered to the Hadapsar site",
                              cfg["catalogue"], "Plot 14", today=date(2026, 12, 14))
    f = p["fields"]
    assert f["qty"] == 2.0 and f["unit"] == "tonne" and f["need_by"] == "2026-12-18"
    assert f["item"]["sku"] == "TMT-12-FE500D" and not p["questions"]
    q = console.parse_request("saria chahiye", cfg["catalogue"], "Plot 14", today=date(2026, 12, 14))
    assert q["fields"]["item"] is None and len(q["questions"]) == 3  # quantity, item, date: asked, never guessed


def test_numbers_come_from_the_text():
    p = console.parse_request("need 12 mm bars", console.config(ROOT / "world")["catalogue"], "s")
    assert p["fields"]["qty"] is None  # "12" is the size, not a quantity


def test_console_page_and_config(srv):
    assert b"Molbhav" in urllib.request.urlopen(srv + "/console").read()
    assert _get(srv + "/api/console/config")["catalogue"]
    assert "innerHTML" not in (ROOT / "src/molbhav/ui/static/console.html").read_text()


def test_settings_validated_and_persisted(srv):
    assert _get(srv + "/api/console/settings")["max_messages_per_run"] == 40
    assert _post(srv + "/api/console/settings", {"max_rounds_per_supplier": 5})["max_rounds_per_supplier"] == 5
    assert _get(srv + "/api/console/settings")["max_rounds_per_supplier"] == 5
    r = _post(srv + "/api/console/settings", {"max_rounds_per_supplier": -1})
    assert r["ok"] is False and "positive" in r["error"]
    assert _post(srv + "/api/console/settings", {"bogus": 1})["ok"] is False


def test_purchases_from_world_history(srv):
    p = _get(srv + "/api/console/purchases")
    assert p["orders"] and p["total"] > 0 and p["suppliers"]


def test_live_session_mock_fills_the_store_and_can_stop(srv):
    cfg = _get(srv + "/api/console/config")
    req = {"text": "x", "fields": {"item": {"sku": "TMT-12-FE500D", "name": "TMT bar 12 mm Fe500D"}, "qty": 2},
           "suppliers": {"S01": "sim", "S02": "human"}}
    r = _post(srv + "/api/console/start", req)
    assert r["run_id"].startswith("live-") and "mock" in r["worker"] and cfg["suppliers"]
    for _ in range(60):  # the mock writes a message every second or so
        v = _get(srv + f"/api/view?run={r['run_id']}")
        if v.get("threads") and any(t["messages"] for t in v["threads"]):
            break
        time.sleep(0.5)
    assert {t["supplier_id"] for t in v["threads"]} == {"S01", "S02"}
    assert any(x["run_id"] == r["run_id"] for x in _get(srv + "/api/runs")["runs"])
    assert _post(srv + "/api/console/stop", {"run": r["run_id"]})["ok"]
    for _ in range(40):
        s = _get(srv + f"/api/console/session?run={r['run_id']}")
        if s["status"] == "stopped":
            break
        time.sleep(0.5)
    assert s["status"] == "stopped"


def test_recorded_run_session_and_sie_feed_use_the_runs_own_log(srv, tmp_path):
    assert _get(srv + "/api/console/session?run=fixture-run")["status"] == "recorded"
    assert _get(srv + "/api/console/sie?run=fixture-run")["feed"] == []  # no bench/sie_usage.jsonl fallback
    d = tmp_path / "live" / "r1"
    d.mkdir(parents=True)
    (d / "sie_usage.jsonl").write_text(json.dumps({"call": "extract", "model": "m", "latency_s": 1.5,
                                                   "serverless": False, "ts": "t"}) + "\n")
    f = console.sie_feed("r1")
    assert f["calls"] == 1 and f["feed"][0]["model"] == "m"
