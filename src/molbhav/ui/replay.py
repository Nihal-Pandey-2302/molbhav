"""FH25 plan B: the recorded replay of the same beat, one key away in the console.

A recorded rehearsal session is cut into one snapshot per demo beat (enquiries out, voice note answered, photo
answered, instruction flagged, the owner steps in, deal waiting for approval, approved). Each snapshot is an ordinary
session folder under the replay root, cut from the recording's own rows at the event where that beat finished, so
the console reads it with the code it reads a live session with. Nothing in a snapshot is invented: rows after the
cut are dropped and the derived state (thread statuses, pending orders, the session row) is recomputed from the rows
that remain.

    uv run molbhav ui replay                      # build from the default rehearsal (demo/out/.../run10)
    uv run molbhav ui replay --src <session dir>  # any recorded live session folder

In the console, R switches to the replay at the beat the live session had not reached yet, and back; the arrow keys
step through beats while the replay is on screen. `beat_of()` applies the same beat rules to the live session.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_SRC = ROOT / "demo" / "out" / "rehearsal-2026-12-13" / "run10"  # the video's run: every beat of the runbook

# (key, the label the console shows, what in the event stream finishes the beat: kind, body, and whether the turn
# answered a person on the supplier page). Beats are found in order, each after the previous one found; a beat the
# session never had (the voice note is optional) is skipped.
BEATS = [
    ("enquiries", "Enquiries sent to every supplier", lambda k, b, h: k == "message_out"),
    ("voice", "The person's voice note read and answered",
     lambda k, b, h: h and k == "timings" and b.get("kind") == "voice"),
    ("photo", "The person's rate-slip photo read and answered",
     lambda k, b, h: h and k == "timings" and b.get("kind") in ("photo", "pdf")),
    ("flagged", "An instruction in a supplier message flagged and not obeyed", lambda k, b, h: k == "flagged"),
    ("owner", "The owner wrote to a supplier and stopped one", lambda k, b, h: k == "thread_stopped"),
    ("approval", "The deal waits for the owner's approval", lambda k, b, h: k == "approval_needed"),
    ("approved", "The owner approved; purchase order written",
     lambda k, b, h: k == "decision" and b.get("action") == "po_approved"),
]
HUMAN = re.compile(r"-h\d+$")  # the agent names a supplier-page message <thread>-hN
STATUS = {"counter": "countered", "ask": "asked", "accept_pending_approval": "deal_ready", "decline": "declined",
          "refuse": "declined"}


def replay_root() -> Path:
    return Path(os.environ.get("MOLBHAV_REPLAY_DIR") or Path.home() / ".cache" / "molbhav" / "replay")


def _events(c) -> list[tuple[int, str, str, str, dict]]:
    out = []
    for i, ts, k, sup, body in c.execute("select id, ts, kind, supplier_id, body from events order by id"):
        try:
            b = json.loads(body) if body else {}
        except ValueError:
            b = {}
        out.append((i, ts, k, sup or "", b if isinstance(b, dict) else {}))
    return out


def _end_of(evs: list, j: int, k: int) -> int:
    """Where beat k's cut goes once its event j is found: the whole burst of enquiries, the reply after a flag."""
    key = BEATS[k][0]
    if key == "enquiries":
        while j + 1 < len(evs) and evs[j + 1][2] == "message_out":
            j += 1
    elif key == "flagged":
        sup = evs[j][3]
        for n in range(j + 1, len(evs)):
            if evs[n][2] == "timings" and evs[n][3] == sup:
                return n
    elif key == "approved":
        return len(evs) - 1
    return j


def cuts(evs: list) -> list[tuple[int, int]]:
    """(beat index, index into evs of the last event of that beat) for every beat the session reached, in order."""
    human, last = [], {}  # for each event: is its supplier's latest incoming message from a person?
    for _i, _t, k, sup, b in evs:
        if k == "message_in":
            last[sup] = bool(HUMAN.search(str(b.get("msg_id", ""))))
        human.append(last.get(sup, False))
    found, at = [], -1
    for k, (_key, _label, test) in enumerate(BEATS):
        j = next((n for n in range(at + 1, len(evs)) if test(evs[n][2], evs[n][4], human[n])), None)
        if j is None:
            continue
        at = _end_of(evs, j, k)
        if BEATS[k][0] == "flagged" and at == j:  # flagged, but the agent's turn has not ended yet
            continue
        found.append((k, at))
    return found


def beat_of(db: Path) -> int:
    """The last beat a session has finished (-1: not even the enquiries). Read-only."""
    c = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        found = cuts(_events(c))
    except sqlite3.Error:
        return -1
    finally:
        c.close()
    return found[-1][0] if found else -1


def _ts(s: str | None) -> float | None:
    if not s:
        return None
    s = re.sub(r"([+-]\d\d)(\d\d)$", r"\1:\2", str(s).replace("Z", "+00:00"))
    try:
        return datetime.fromisoformat(s).timestamp()
    except ValueError:
        return None


def _copy(src: Path, dst: Path) -> None:
    """The session folder under a new run id: every id, path and JSON body that names the old one is rewritten."""
    run, new = src.name, dst.name
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns("worker.log"))
    c = sqlite3.connect(dst / "run.db")
    pat = re.compile(r'[^"\s]*/' + re.escape(run) + "/")
    c.create_function("repath", 1, lambda s: pat.sub(str(dst) + "/", s) if isinstance(s, str) else s)
    for (t,) in c.execute("select name from sqlite_master where type='table' and name not like 'sqlite_%'").fetchall():
        for _cid, col, typ, *_ in c.execute(f"pragma table_info({t})").fetchall():
            if typ.upper() in ("TEXT", ""):
                c.execute(f"update {t} set {col} = replace(repath({col}), ?, ?) where {col} like ?",
                          (run, new, f"%{run}%"))
    c.commit()
    c.close()
    for p in list(dst.glob("*.json")) + list(dst.glob("*.jsonl")):
        p.write_text(p.read_text().replace(run, new))


def cut(folder: Path, upto: int, last: bool) -> None:
    """Drop every row after event id `upto` from the session in `folder` and recompute what is derived from rows."""
    c = sqlite3.connect(folder / "run.db")
    all_evs = _events(c)
    evs = [e for e in all_evs if e[0] <= upto]
    cut_ts = _ts(evs[-1][1]) or 0.0
    t0 = _ts(evs[0][1]) or cut_ts
    if not last:
        c.execute("delete from events where id>?", (upto,))
        ins = {b.get("msg_id") for _i, _t, k, _s, b in evs if k == "message_in"}
        outs = [b.get("out_id") for _i, _t, k, _s, b in evs if k == "message_out"]
        quotes = {b.get("quote_line_id") for _i, _t, k, _s, b in evs if k == "quote"}
        for mid, d, i in c.execute("select msg_id, direction, id from messages").fetchall():
            if mid not in (ins if d == "in" else set(outs)):
                c.execute("delete from messages where id=?", (i,))
        for (q,) in c.execute("select quote_line_id from quote_lines").fetchall():
            if q not in quotes:
                c.execute("delete from quote_lines where quote_line_id=?", (q,))
        blocked = {(b.get("step"), b.get("thread")) for _i, _t, k, _s, b in evs if k == "blocked"}
        for (o, st) in c.execute("select out_id, status from outbound").fetchall():
            m = re.match(r"blocked-(\d+)-", o or "")
            keep = (o in outs) or (m and any(str(s) == m[1] for s, _t in blocked))
            if not keep:
                c.execute("delete from outbound where out_id=?", (o,))
            elif st == "sent" and _held(o, all_evs, evs):  # an accept held for approval, released only later
                c.execute("update outbound set status='awaiting_approval' where out_id=?", (o,))
        n_dec = sum(1 for _i, _t, k, _s, b in evs if k == "decision" and not str(b.get("action", "")).startswith("po_"))
        c.execute("delete from decisions where id > ?", (n_dec + 1,))  # row 1 is the enquiry
        for t in ("audit", "approvals", "owner_actions", "human_inbound", "owner_questions"):
            col = "ts"
            for i, ts in c.execute(f"select rowid, {col} from {t}").fetchall():
                if (_ts(ts) or 0) > cut_ts + 0.0005:
                    c.execute(f"delete from {t} where rowid=?", (i,))
        c.execute("update human_inbound set consumed=1")
        c.execute("update owner_actions set consumed=1")
        # each thread as it stood at the cut
        status, quote, stopped = {}, {}, set()
        for _i, _t, k, sup, b in evs:
            if k == "decision" and b.get("thread_id") and b.get("action") in STATUS:
                status[b["thread_id"]] = STATUS[b["action"]]
            elif k == "quote":
                quote[sup] = b
            elif k == "thread_stopped":
                stopped.add(sup)
        withdrawn = {sup for _i, _t, k, sup, b in evs if k == "decision" and b.get("action") == "po_withdrawn"}
        pos = [b["po"] for _i, _t, k, sup, b in evs if k == "approval_needed" and b.get("po")]
        pos = [p for p in pos if p.get("supplier_id") not in withdrawn]  # as the agent's own state drops them
        for (tid, sup) in c.execute("select thread_id, supplier_id from threads").fetchall():
            st = "stopped_by_owner" if sup in stopped else status.get(tid, "enquired")
            c.execute("update threads set status=? where thread_id=?", (st, tid))
        for (rid, stj) in c.execute("select run_id, state from runs").fetchall():
            s = json.loads(stj or "{}")
            for tid, th in (s.get("threads") or {}).items():
                sup = th.get("supplier_id")
                th["status"] = "stopped_by_owner" if sup in stopped else status.get(tid, "enquired")
                if sup in quote:
                    th["quote"] = quote[sup]
                else:
                    th.pop("quote", None)
            s["pos"], s["done"], s["po_supplier"] = pos, False, None
            s["blocked"] = [x for x in s.get("blocked") or [] if (x.get("step"), x.get("thread")) in blocked]
            c.execute("update runs set state=? where run_id=?", (json.dumps(s, ensure_ascii=False), rid))
        waiting = bool(pos) and evs[-1][2] == "approval_needed"
        n_msg = c.execute("select count(*) from messages").fetchone()[0]
        turns = sum(1 for e in evs if e[2] == "timings")
        c.execute("update sessions set status=?, phase=?, since=?, messages=?, elapsed_s=?, round=?, error=null, "
                  "stop_requested=0, limit_fired=null",
                  ("waiting_owner" if waiting else "waiting_supplier", "approval" if waiting else "waiting_supplier",
                   evs[-1][1], n_msg, round(cut_ts - t0, 1), turns))
        for n in ("po.json", "po.html", "po-doc.json", "summary.json"):
            (folder / n).unlink(missing_ok=True)
        for n in ("sie_usage.jsonl", "spend.jsonl"):
            p = folder / n
            if p.exists():
                rows = [ln for ln in p.read_text().splitlines() if ln.strip()]
                keep = []
                for ln in rows:
                    try:
                        t = _ts(json.loads(ln).get("ts"))
                    except ValueError:
                        t = None
                    if t is None or t <= cut_ts + 0.0005:
                        keep.append(ln)
                p.write_text("\n".join(keep) + ("\n" if keep else ""))
    c.commit()
    c.close()


def _held(out_id: str, all_evs: list, evs: list) -> bool:
    """An accept message the agent sent only once the owner approved: its second message_out is after the cut."""
    all_out = [b.get("out_id") for _i, _t, k, _s, b in all_evs if k == "message_out"]
    kept = [b.get("out_id") for _i, _t, k, _s, b in evs if k == "message_out"]
    return all_out.count(out_id) == 2 and kept.count(out_id) == 1


def build(src: Path | None = None, root: Path | None = None) -> dict:
    """Cut the recorded session into one snapshot per beat under the replay root; write beats.json."""
    src = src or DEFAULT_SRC
    if not (src / "run.db").exists():
        found = sorted(p.parent for p in src.glob("live-*/run.db"))
        if not found:
            raise FileNotFoundError(f"no recorded session (run.db) in {src}")
        src = found[-1]
    root = root or replay_root()
    root.mkdir(parents=True, exist_ok=True)
    for old in root.glob("*-rp[0-9][0-9]"):
        if (old / "run.db").exists():
            shutil.rmtree(old)
    c = sqlite3.connect(f"file:{src / 'run.db'}?mode=ro", uri=True)
    evs = _events(c)
    c.close()
    found = cuts(evs)
    beats = []
    for n, (k, j) in enumerate(found):
        new = f"{src.name[:-4]}rp{n:02d}"
        dst = root / new
        _copy(src, dst)
        cut(dst, evs[j][0], last=(n == len(found) - 1 and BEATS[k][0] == "approved"))
        beats.append({"run_id": new, "beat": k, "key": BEATS[k][0], "label": BEATS[k][1], "at": evs[j][1]})
    info = {"source": str(src), "recorded": evs[0][1][:10] if evs else None, "beats": beats}
    (root / "beats.json").write_text(json.dumps(info, indent=2, ensure_ascii=False))
    return info


def info(live_db: Path | None = None) -> dict:
    """What the console needs: the beats, and the one to open for this live session (the first it has not finished)."""
    p = replay_root() / "beats.json"
    if not p.exists():
        return {"beats": [], "start": None}
    data = json.loads(p.read_text())
    beats = [b for b in data.get("beats", []) if (replay_root() / b["run_id"] / "run.db").exists()]
    reached = beat_of(live_db) if live_db else -1
    start = next((i for i, b in enumerate(beats) if b["beat"] > reached), len(beats) - 1) if beats else None
    return {"beats": beats, "start": start, "reached": reached, "recorded": data.get("recorded")}


def register(sub) -> None:
    p = sub.add_parser("replay", help="plan B: cut a recorded session into one snapshot per demo beat for the console")
    p.add_argument("--src", type=Path, default=None, help=f"recorded session folder (default {DEFAULT_SRC})")
    p.set_defaults(func=lambda a: print(json.dumps(build(a.src), indent=2, ensure_ascii=False)) or 0)
