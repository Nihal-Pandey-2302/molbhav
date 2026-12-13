import json
import threading
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

from molbhav.ui import data, fixture
from molbhav.ui.server import make_handler


def _setup(tmp_path):
    db = tmp_path / "f.db"
    run = fixture.build(db)
    fixture.media(db)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(
        db, fixture.BUYER, fixture.CATALOGUE, tmp_path, run, (tmp_path / "media",)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return db, run, srv, f"http://127.0.0.1:{srv.server_port}"


def _post(url, body):
    req = urllib.request.Request(url, json.dumps(body).encode(), method="POST")
    return json.loads(urllib.request.urlopen(req).read())


def test_view_from_store(tmp_path):
    _db, run, srv, base = _setup(tmp_path)
    v = json.loads(urllib.request.urlopen(f"{base}/api/view?run={run}").read())
    assert {t["thread_id"] for t in v["threads"]} == {"t1", "t2", "t3"}
    rows = {r["supplier_id"]: r for r in v["table"]}
    assert rows["s1"]["landed"]["complete"] and rows["s1"]["landed"]["trail"]
    assert not rows["s2"]["landed"]["complete"] and "gst_included" in rows["s2"]["landed"]["missing"]
    assert len(v["blocked"]) == 1
    assert [i["ref"] for i in v["inbox"]] == ["po1"]
    assert v["inbox"][0]["message"].startswith("We accept")
    t1 = next(t for t in v["threads"] if t["thread_id"] == "t1")
    assert t1["messages"][0]["quote_lines"][0]["quote_line_id"] == "q1"
    srv.shutdown()


def test_approve_and_say_write_only_ui_tables(tmp_path):
    db, run, srv, base = _setup(tmp_path)
    assert _post(f"{base}/api/decide", {"run": run, "ref": "po1", "kind": "po", "decision": "approve"})["ok"]
    assert not _post_err(f"{base}/api/decide", {"run": run, "ref": "x", "decision": "maybe"})
    assert _post(f"{base}/api/say", {"run": run, "thread_id": "t1", "text": "55000 final"})["ok"]
    c = data.connect(db)
    assert c.execute("select decision from approvals where ref='po1'").fetchone()[0] == "approve"
    assert c.execute("select text from human_inbound").fetchone()[0] == "55000 final"
    v = data.view(c, run, fixture.BUYER, fixture.CATALOGUE)
    assert next(i for i in v["inbox"] if i["ref"] == "po1")["decision"] == "approve"
    srv.shutdown()


def _post_err(url, body):
    try:
        return _post(url, body)["ok"]
    except urllib.error.HTTPError:
        return False


def test_media_confined_to_world_and_bench(tmp_path):
    _db, _run, srv, base = _setup(tmp_path)
    ok = urllib.request.urlopen(f"{base}/media?path={tmp_path}/media/slip.jpg")
    assert ok.status == 200
    (tmp_path / "secret.txt").write_text("x")
    for bad in ("secret.txt", "../secret.txt", "world/../secret.txt", "/etc/passwd", f"{tmp_path}/media/../secret.txt"):
        try:
            urllib.request.urlopen(f"{base}/media?path={bad}")
            raise AssertionError(bad)
        except urllib.error.HTTPError as e:
            assert e.code == 404
    srv.shutdown()


def test_page_has_no_innerhtml():
    html = (Path(data.__file__).parent / "static" / "index.html").read_text()
    assert "innerHTML" not in html


def test_real_runner_layout_po_json_and_blocked_state(tmp_path):
    import sqlite3

    db, run, srv, base = _setup(tmp_path)
    c = sqlite3.connect(db)
    st = json.loads(c.execute("select state from runs").fetchone()[0])
    st.pop("pos")
    st["blocked"] = [{"thread": "t1", "text": "Doosre ne 40000", "failures": ["40000 has no record"]}]
    c.execute("update runs set state=?", (json.dumps(st),))
    c.commit()
    (tmp_path / "po.json").write_text(json.dumps({"po_id": "p9", "supplier_id": "s1", "total": 5.0,
                                                  "advance_pct": 0, "status": "awaiting_approval"}))
    v = json.loads(urllib.request.urlopen(f"{base}/api/view?run={run}").read())
    assert [i["ref"] for i in v["inbox"]] == ["p9"]
    assert any("40000 has no record" in str(b["claims"]) for b in v["blocked"])
    srv.shutdown()


def test_table_shows_latest_quote_and_accepted_po_line():
    from molbhav.ui.data import _latest

    t = [{"supplier_id": "S", "sku": "A", "raw_item": "x", "quote_line_id": "q1",
          "landed": {"total": 100.0, "complete": True}},
         {"supplier_id": "S", "sku": "A", "raw_item": "x", "quote_line_id": "q2",
          "landed": {"total": 90.0, "complete": True}},
         {"supplier_id": "T", "sku": None, "raw_item": "", "quote_line_id": "q3", "landed": None}]
    rows = _latest(t, [{"po_id": "p", "supplier_id": "S",
                        "lines": [{"sku": "A", "landed_per_unit": 85.0, "trail": ["t"]}]}])
    assert len(rows) == 1 and rows[0]["first_total"] == 100.0
    assert rows[0]["landed"]["total"] == 85.0 and rows[0]["accepted"]


def test_spans_may_hold_markers_not_spans():
    from molbhav.ui.data import _spans

    q = {"spans": {"rate": {"msg_id": "m1", "start": 0, "end": 1, "text": "x"}, "_unverified": ["rate"]}}
    assert [s["msg_id"] for s in _spans(q)] == ["m1"] and _spans({"spans": {"_unverified": ["rate"]}}) == []


def test_blocked_outbound_row_in_the_agents_shape(tmp_path):
    import sqlite3

    db, run, srv, base = _setup(tmp_path)
    c = sqlite3.connect(db)
    c.execute("update outbound set body=? where status='blocked'",
              (json.dumps({"step": 3, "thread": "t1", "attempt": 1, "text": "bad draft",
                           "failures": ["40000 has no record"]}),))
    c.commit()
    v = json.loads(urllib.request.urlopen(f"{base}/api/view?run={run}").read())
    assert v["blocked"][0]["text"] == "bad draft" and v["blocked"][0]["claims"][0]["supported"] is False
    srv.shutdown()


def test_unreadable_input_shows_the_read_error(tmp_path):
    import sqlite3

    db, run, srv, base = _setup(tmp_path)
    c = sqlite3.connect(db)
    c.execute("insert into audit(run_id,step,ts,actor,tool,policy,body) values(?,?,?,?,?,?,?)",
              (run, 9, "t", "agent", "intake_failed", "deny",
               json.dumps({"tool": "intake_failed", "args": {"msg_id": "m2", "kind": "voice"},
                           "result_digest": "ServerError: model is unloading"})))
    c.commit()
    v = json.loads(urllib.request.urlopen(f"{base}/api/view?run={run}").read())
    m2 = next(m for t in v["threads"] for m in t["messages"] if m.get("msg_id") == "m2")
    assert "unloading" in m2["read_error"]
    srv.shutdown()


def test_media_from_a_removed_worktree_resolves_inside_the_repo(tmp_path):
    (tmp_path / "world").mkdir()
    (tmp_path / "world" / "slip.jpg").write_bytes(b"x")
    gone = f"/somewhere/repo/bench/cache/wt-{'a' * 40}/world/slip.jpg"
    assert data.media_path(gone, tmp_path) == (tmp_path / "world" / "slip.jpg").resolve()
    assert data.media_path(f"/somewhere/repo/bench/cache/wt-{'a' * 40}/../../etc/passwd", tmp_path) is None


def test_media_serves_byte_ranges(tmp_path):
    """Voice notes show their length before play: the browser reads the end of the file with a Range request."""
    _db, _run, srv, base = _setup(tmp_path)
    (tmp_path / "media").mkdir(exist_ok=True)
    (tmp_path / "media" / "note.ogg").write_bytes(bytes(range(256)) * 4)
    url = f"{base}/media?path={tmp_path}/media/note.ogg"
    full = urllib.request.urlopen(url)
    assert full.status == 200 and full.headers["accept-ranges"] == "bytes" and full.headers["content-length"] == "1024"
    part = urllib.request.urlopen(urllib.request.Request(url, headers={"Range": "bytes=1000-"}))
    assert part.status == 206 and part.headers["content-range"] == "bytes 1000-1023/1024" and len(part.read()) == 24
    tail = urllib.request.urlopen(urllib.request.Request(url, headers={"Range": "bytes=-4"}))
    assert tail.status == 206 and tail.read() == bytes([252, 253, 254, 255])
    srv.shutdown()
