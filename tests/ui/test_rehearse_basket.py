"""The rehearsal's basket step waits for the replacement card when the one it read was replaced before the click."""
import importlib.util
import io
import json
import sys
import urllib.error
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _load():
    sys.path.insert(0, str(ROOT / "demo"))
    spec = importlib.util.spec_from_file_location("rehearse_basket", ROOT / "demo/rehearse.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_a_replaced_basket_card_is_not_the_end(tmp_path, monkeypatch):
    m = _load()
    card = lambda ref: {"kind": "po", "status": "awaiting_approval", "ref": ref, "po": {"total": 1},
                        "shown": [{"sku": "TMT-12-FE500D", "rate": 54000}]}
    views = iter([{"inbox": [card("po-1")]}, {"inbox": [card("po-2")]}])
    calls, notes = [], []

    def api(port, path, body=None, timeout=60):
        calls.append((path, body))
        if path == "/api/console/start":
            return {"run_id": "r"}
        if path.startswith("/api/console/questions"):
            return {"questions": []}
        if path.startswith("/api/view"):
            return next(views)
        if path.startswith("/api/console/session"):
            return {"status": "done"}
        if path == "/api/decide" and body["ref"] == "po-1":
            raise urllib.error.HTTPError(path, 400, "Bad Request", {}, io.BytesIO(json.dumps(
                {"ok": False, "error": "Price changed: a newer offer replaced this order."}).encode()))
        return {"ok": True}

    monkeypatch.setattr(m, "_api", api)
    monkeypatch.setattr(m.time, "sleep", lambda s: None)
    monkeypatch.setattr(m, "basket_money", lambda run_dir, shown: [{"ok": True}])
    out = m.basket_stage(1, tmp_path, lambda *a: notes.append(a))
    assert out["ok"] is True
    assert [b["ref"] for p, b in calls if p == "/api/decide"] == ["po-1", "po-2"]
    assert any(n[0] == "basket card replaced" for n in notes)
