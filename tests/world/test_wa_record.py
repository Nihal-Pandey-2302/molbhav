"""wa_record: counts only, never numbers, ids, hosts or text."""
import json
import sqlite3

from molbhav.store.store import Store
from molbhav.world.wa_record import collect, write


def test_record_has_counts_and_nothing_private(tmp_path):
    d = tmp_path / "live" / "r1"
    st = Store(d / "run.db", run_id="r1", live=True)
    for i, (k, thread) in enumerate([("text", "r1-S02"), ("text", "r1-S02"), ("photo", "r1-S02"), ("voice", "r1-S02"),
                                      ("text", "r1-S04")]):
        st.db.execute("insert into human_inbound(run_id, thread_id, text, ts, kind) values(?,?,?,?,?)",
                      ("r1", thread, "PRIVATE-TEXT-919000000022", f"2026-12-17T10:0{i}:00+00:00", k))
    st.db.commit()
    led = sqlite3.connect(d / "wa_bridge.db")
    led.execute("create table wa_out(out_id text primary key, thread_id text, supplier_id text, state text, external_id text, reason text, ts text)")
    for oid, state in (("o1", "sent"), ("o2", "sent"), ("o3", "failed"), ("template:r1-S02", "sent")):
        led.execute("insert into wa_out values(?,?,?,?,?,?,?)", (oid, "r1-S02", "S02", state, "wamid.SECRET", "", "2026-12-17T10:00:09+00:00"))
    led.commit()
    (tmp_path / "live" / "judge-side.jsonl").write_text("\n".join(json.dumps(x) for x in (
        {"m": "POST", "path": "/wa/webhook", "status": 200}, {"m": "POST", "path": "/wa/webhook", "status": 403},
        {"m": "GET", "path": "/wa/webhook", "status": 200}, {"m": "GET", "path": "/judge", "status": 200})))
    rec = collect(tmp_path / "live", "r1", ["S02"])
    assert rec["inbound"] == {"total": 4, "text": 2, "photo": 1, "voice": 1, "pdf": 0, "other": 0}  # S04 is not a WhatsApp seat
    assert rec["outbound"]["messages_sent"] == 2 and rec["outbound"]["messages_failed"] == 1 and rec["outbound"]["templates_sent"] == 1
    assert rec["webhook"] == {"requests": 3, "by_method_and_status": {"GET 200": 1, "POST 200": 1, "POST 403": 1}}
    p = write(rec, "t", tmp_path / "res")
    body = (p / "SUMMARY.md").read_text() + (p / "summary.json").read_text()
    for secret in ("PRIVATE-TEXT", "919000000022", "wamid", "SECRET"):
        assert secret not in body
    assert "templates sent: 1" in body.lower().replace("window-opening templates sent: 1", "templates sent: 1")
