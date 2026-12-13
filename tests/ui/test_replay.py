"""FH25 plan B: a recorded session cut into one snapshot per demo beat, and the console's lookup of them."""

from __future__ import annotations

import json
import sqlite3

from molbhav.ui import console, replay

SCHEMA = """
create table runs(run_id text primary key, scenario_id text, config text, requirement text, state text, updated text);
create table threads(run_id text, thread_id text, supplier_id text, status text, primary key(run_id, thread_id));
create table messages(id integer primary key, run_id text, thread_id text, direction text, msg_id text, ts text, body text);
create table quote_lines(run_id text, quote_line_id text, thread_id text, supplier_id text, body text,
  primary key(run_id, quote_line_id));
create table decisions(id integer primary key, run_id text, thread_id text, action text, reason text, rules text, body text);
create table outbound(run_id text, out_id text, thread_id text, status text, body text, primary key(run_id, out_id));
create table approvals(run_id text, ref text, kind text, decision text, ts text, by text, primary key(run_id, ref));
create table human_inbound(id integer primary key, run_id text, thread_id text, text text, ts text,
  consumed integer default 0, kind text, raw_path text);
create table audit(id integer primary key, run_id text, step integer, ts text, actor text, tool text, policy text, body text);
create table sessions(run_id text primary key, status text, phase text, since text, round integer default 0,
  messages integer default 0, elapsed_s real default 0, limit_fired text, error text, stop_requested integer default 0,
  settings text);
create table events(id integer primary key, ts text, kind text, thread_id text, supplier_id text, ref text, body text);
create table owner_questions(id integer primary key autoincrement, ts text, kind text, text text, options text,
  answer text, answered_ts text);
create table owner_actions(id integer primary key autoincrement, ts text, kind text, supplier_id text, body text,
  consumed integer default 0, result text);
"""


def _recording(folder):
    """A small finished session in the agent's shapes: enquiries, a simulated photo quote, the person's voice note,
    their photo, a flagged instruction, the owner's stop, the approval and the approved order."""
    run = folder.name
    folder.mkdir(parents=True)
    (folder / "uploads").mkdir()
    c = sqlite3.connect(folder / "run.db")
    c.executescript(SCHEMA)
    t = lambda s: f"2026-12-13T17:{s // 60:02d}:{s % 60:02d}.000+00:00"
    ev = []

    def e(s, kind, sup, body):
        ev.append((t(s), kind, f"{run}-{sup}" if sup else "", sup, body.get("msg_id") or body.get("out_id") or "",
                   json.dumps(body)))

    for n, sup in enumerate(("S01", "S02"), 1):
        e(1, "message_out", sup, {"out_id": f"{run}-o{n}"})
    e(5, "message_in", "S02", {"msg_id": "S02-r1"})
    e(5, "quote", "S02", {"quote_line_id": "S02-r1-q1", "supplier_id": "S02", "rate": 60000})
    e(6, "decision", "S02", {"thread_id": f"{run}-S02", "action": "counter"})
    e(6, "message_out", "S02", {"out_id": f"{run}-o3"})
    e(6, "timings", "S02", {"kind": "photo", "turn_s": 1})  # a simulated supplier's photo: not the person's beat
    for s, k, h in ((10, "voice", "h1"), (20, "photo", "h2")):
        e(s, "message_in", "S01", {"msg_id": f"{run}-S01-{h}"})
        e(s, "quote", "S01", {"quote_line_id": f"{run}-S01-{h}-q1", "supplier_id": "S01", "rate": 55000 + s})
        e(s + 1, "decision", "S01", {"thread_id": f"{run}-S01", "action": "counter"})
        e(s + 1, "message_out", "S01", {"out_id": f"{run}-o{s}"})
        e(s + 1, "timings", "S01", {"kind": k, "turn_s": 1})
    e(25, "decision", "S02", {"thread_id": f"{run}-S02", "action": "accept_pending_approval"})
    e(25, "message_out", "S02", {"out_id": f"{run}-oacc"})
    e(26, "approval_needed", "S02", {"po": {"po_id": f"{run}-po1", "supplier_id": "S02", "status": "awaiting_approval"}})
    e(30, "message_in", "S01", {"msg_id": f"{run}-S01-h3"})
    e(30, "flagged", "S01", {"verdict": "flag"})
    e(30, "decision", "S01", {"thread_id": f"{run}-S01", "action": "hold"})
    e(31, "message_out", "S01", {"out_id": f"{run}-ohold"})
    e(31, "timings", "S01", {"kind": "text", "turn_s": 1})
    e(40, "decision", "S02", {"action": "po_withdrawn"})
    e(40, "thread_stopped", "S02", {"by": "owner"})
    e(45, "decision", "S01", {"thread_id": f"{run}-S01", "action": "accept_pending_approval"})
    e(45, "message_out", "S01", {"out_id": f"{run}-oacc1"})
    e(46, "approval_needed", "S01", {"po": {"po_id": f"{run}-po2", "supplier_id": "S01", "status": "awaiting_approval"}})
    e(50, "message_out", "S01", {"out_id": f"{run}-oacc1"})
    e(50, "decision", "S01", {"action": "po_approved"})
    e(50, "session_summary", "", {"lines": []})
    c.executemany("insert into events(ts, kind, thread_id, supplier_id, ref, body) values(?,?,?,?,?,?)", ev)
    outs = [json.loads(b)["out_id"] for _t, k, _th, _s, _r, b in ev if k == "message_out"]
    for o in dict.fromkeys(outs):
        c.execute("insert into messages(run_id, thread_id, direction, msg_id, ts, body) values(?,?,?,?,?,?)",
                  (run, "", "out", o, t(1), "{}"))
        c.execute("insert into outbound values(?,?,?,?,?)", (run, o, "", "sent", "{}"))
    for _t, k, _th, _s, _r, b in ev:
        if k == "message_in":
            c.execute("insert into messages(run_id, thread_id, direction, msg_id, ts, body) values(?,?,?,?,?,?)",
                      (run, "", "in", json.loads(b)["msg_id"], _t[:19] + "+00:00", "{}"))
        if k == "quote":
            q = json.loads(b)
            c.execute("insert into quote_lines values(?,?,?,?,?)", (run, q["quote_line_id"], "", q["supplier_id"], b))
    c.execute("insert into decisions(run_id, thread_id, action) values(?,?,?)", (run, "*", "ask"))
    for _t, k, th, _s, _r, b in ev:
        a = json.loads(b).get("action", "")
        if k == "decision" and not a.startswith("po_"):
            c.execute("insert into decisions(run_id, thread_id, action) values(?,?,?)", (run, th, a))
    for s, kind in ((9, "voice"), (19, "photo"), (29, "text")):
        c.execute("insert into human_inbound(run_id, thread_id, text, ts, consumed, kind) values(?,?,?,?,1,?)",
                  (run, f"{run}-S01", "", t(s), kind))
    c.execute("insert into approvals values(?,?,?,?,?,?)", (run, f"{run}-po2", "po", "approve", t(50), "human"))
    c.execute("insert into owner_actions(ts, kind, supplier_id, body, consumed) values(?,?,?,?,1)",
              (t(39), "stop_thread", "S02", "{}"))
    for sup, st in (("S01", "deal_ready"), ("S02", "stopped_by_owner")):
        c.execute("insert into threads values(?,?,?,?)", (run, f"{run}-{sup}", sup, st))
    state = {"threads": {f"{run}-{s}": {"thread_id": f"{run}-{s}", "supplier_id": s, "status": "x", "quote": {}}
                         for s in ("S01", "S02")},
             "pos": [{"po_id": f"{run}-po2", "supplier_id": "S01"}], "done": True, "po_supplier": "S01", "blocked": []}
    c.execute("insert into runs(run_id, state) values(?,?)", (run, json.dumps(state)))
    c.execute("insert into sessions(run_id, status, phase, since, elapsed_s) values(?,?,?,?,?)",
              (run, "done", "closed", t(50), 49))
    c.commit()
    c.close()
    (folder / "po.json").write_text(json.dumps({"po_id": f"{run}-po2", "status": "approved"}))
    (folder / "request.json").write_text(json.dumps({"run_id": run}))
    (folder / "sie_usage.jsonl").write_text("\n".join(json.dumps({"msg_id": run, "ts": t(s).replace(".000+00:00", "+0000")})
                                                      for s in (2, 12, 48)) + "\n")


def test_beats_are_cut_in_order_from_the_recording_and_skip_the_simulated_suppliers_photo(tmp_path, monkeypatch):
    monkeypatch.setenv("MOLBHAV_REPLAY_DIR", str(tmp_path / "replay"))
    src = tmp_path / "rec" / "live-20261213-170000-abcd"
    _recording(src)
    info = replay.build(src.parent)
    assert [b["key"] for b in info["beats"]] == [k for k, _l, _t in replay.BEATS]
    at = {b["key"]: b["at"][14:19] for b in info["beats"]}
    assert at == {"enquiries": "00:01", "voice": "00:11", "photo": "00:21", "flagged": "00:31", "owner": "00:40",
                  "approval": "00:46", "approved": "00:50"}  # the person's photo, not S02's at 00:06
    snap = {b["key"]: tmp_path / "replay" / b["run_id"] for b in info["beats"]}
    assert all(b["run_id"].startswith("live-20261213-170000-rp") for b in info["beats"])

    def q(key, sql):
        c = sqlite3.connect(snap[key] / "run.db")
        try:
            return c.execute(sql).fetchall()
        finally:
            c.close()

    # the voice beat: nothing after it, the derived state recomputed from what is left
    assert q("voice", "select max(ts) from events")[0][0][14:19] == "00:11"
    assert sorted(r[0] for r in q("voice", "select status from threads")) == ["countered", "countered"]
    assert [r[0] for r in q("voice", "select kind from human_inbound")] == ["voice"]
    assert q("voice", "select count(*) from decisions")[0][0] == 3  # the enquiry row, S02's counter, S01's counter
    st, ph, rnd = q("voice", "select status, phase, round from sessions")[0]
    assert (st, ph, rnd) == ("waiting_supplier", "waiting_supplier", 2)
    assert not (snap["voice"] / "po.json").exists()
    assert len((snap["voice"] / "sie_usage.jsonl").read_text().splitlines()) == 1  # 00:02 only; 00:12 is after
    assert "abcd" not in (snap["voice"] / "request.json").read_text()
    # S02's order waits until the owner stops S02; then S01's waits and the session needs the owner
    pos = lambda k: [p["po_id"][-3:] for p in json.loads(q(k, "select state from runs")[0][0])["pos"]]
    assert (pos("flagged"), pos("owner"), pos("approval")) == (["po1"], [], ["po2"])
    assert q("approval", "select status, phase from sessions")[0] == ("waiting_owner", "approval")
    assert q("approval", "select status from outbound where out_id like '%oacc1'")[0][0] == "awaiting_approval"
    assert q("approval", "select count(*) from approvals")[0][0] == 0
    assert q("owner", "select status from threads where supplier_id='S02'")[0][0] == "stopped_by_owner"
    assert q("approved", "select status from sessions")[0][0] == "done" and (snap["approved"] / "po.json").exists()
    # the beat rules applied to a session give how far it got
    assert [replay.beat_of(snap[k] / "run.db") for k in snap] == list(range(len(replay.BEATS)))


def test_console_opens_the_first_beat_the_live_session_has_not_reached_and_refuses_writes(tmp_path, monkeypatch):
    monkeypatch.setenv("MOLBHAV_REPLAY_DIR", str(tmp_path / "replay"))
    monkeypatch.setenv("MOLBHAV_LIVE_DIR", str(tmp_path / "live"))
    src = tmp_path / "rec" / "live-20261213-170000-abcd"
    _recording(src)
    info = replay.build(src)
    live = tmp_path / "live" / "live-20261214-100000-beef"  # a live session that got as far as the voice note
    replay._copy(src, live)
    voice = next(b["at"] for b in info["beats"] if b["key"] == "voice")
    c = sqlite3.connect(live / "run.db")
    upto = c.execute("select max(id) from events where ts<=?", (voice,)).fetchone()[0]
    c.close()
    replay.cut(live, upto, last=False)
    r = console.replay_info(live.name)
    assert r["reached"] == 1 and r["beats"][r["start"]]["key"] == "photo"
    assert console.replay_info(None)["beats"][console.replay_info(None)["start"]]["key"] == "enquiries"
    snap = r["beats"][r["start"]]["run_id"]
    assert console.live_db(snap) == tmp_path / "replay" / snap / "run.db"  # the console reads a beat like a session
    assert console.is_replay(snap) and not console.is_replay(live.name)
    assert snap not in [x["run_id"] for x in console.live_runs()]  # beats are not listed as negotiations
    assert console.live_status(snap)["status"] == "waiting_supplier"


def test_no_replay_built_says_so(tmp_path, monkeypatch):
    monkeypatch.setenv("MOLBHAV_REPLAY_DIR", str(tmp_path / "none"))
    assert console.replay_info(None) == {"beats": [], "start": None}
