"""SQLite store: requirements, threads, messages, quote lines, decisions, outbound messages and a
full audit log. A run stops and resumes from the latest state snapshot. Path comes from config
(`MOLBHAV_DB`, default bench/molbhav.db)."""

from __future__ import annotations

import json
import os
import sqlite3
from dataclasses import asdict
from pathlib import Path

from molbhav.contracts import (
    AuditEvent,
    Decision,
    InboundMessage,
    OutboundMessage,
    QuoteLine,
)

ROOT = Path(__file__).resolve().parents[3]
SCHEMA = """
create table if not exists runs(run_id text primary key, scenario_id text, config text,
  requirement text, state text, updated text default current_timestamp);
create table if not exists threads(run_id text, thread_id text, supplier_id text, status text,
  primary key(run_id, thread_id));
create table if not exists messages(id integer primary key, run_id text, thread_id text,
  direction text, msg_id text, ts text, body text);
create table if not exists quote_lines(run_id text, quote_line_id text, thread_id text,
  supplier_id text, body text, primary key(run_id, quote_line_id));
create table if not exists decisions(id integer primary key, run_id text, thread_id text,
  action text, reason text, rules text, body text);
create table if not exists outbound(run_id text, out_id text, thread_id text, status text,
  body text, primary key(run_id, out_id));
create table if not exists approvals(run_id text, ref text, kind text, decision text, ts text,
  by text, primary key(run_id, ref));
create table if not exists human_inbound(id integer primary key, run_id text, thread_id text,
  text text, ts text, consumed integer default 0);
create table if not exists audit(id integer primary key, run_id text, step integer, ts text,
  actor text, tool text, policy text, body text);
"""


def default_path() -> Path:
    return Path(os.environ.get("MOLBHAV_DB") or ROOT / "bench/molbhav.db")


class Store:
    def __init__(self, path: str | Path | None = None, run_id: str = "run"):
        self.path = Path(path) if path else default_path()
        if str(self.path) != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(self.path))
        self.db.executescript(SCHEMA)
        self.run_id = run_id

    def close(self) -> None:
        self.db.commit()
        self.db.close()

    # ---- run + state snapshot (resume)
    def start_run(self, scenario_id: str, config: str, requirement: dict) -> None:
        self.db.execute("insert or ignore into runs(run_id, scenario_id, config, requirement) "
                        "values(?,?,?,?)",
                        (self.run_id, scenario_id, config, json.dumps(requirement)))
        self.db.commit()

    def save_state(self, state: dict) -> None:
        self.db.execute("update runs set state=?, updated=current_timestamp where run_id=?",
                        (json.dumps(state, ensure_ascii=False), self.run_id))
        for tid, th in state.get("threads", {}).items():
            self.db.execute("insert or replace into threads values(?,?,?,?)",
                            (self.run_id, tid, th["supplier_id"], th["status"]))
        self.db.commit()

    def load_state(self) -> dict | None:
        r = self.db.execute("select state from runs where run_id=?", (self.run_id,)).fetchone()
        return json.loads(r[0]) if r and r[0] else None

    # ---- append-only records
    def add_inbound(self, m: InboundMessage) -> None:
        self.db.execute("insert into messages(run_id,thread_id,direction,msg_id,ts,body) "
                        "values(?,?,?,?,?,?)", (self.run_id, m.thread_id, "in", m.msg_id, m.ts,
                                                json.dumps(asdict(m), ensure_ascii=False)))
        self.db.commit()

    def add_outbound(self, m: OutboundMessage, status: str, ts: str = "") -> None:
        self.db.execute("insert or replace into outbound values(?,?,?,?,?)",
                        (self.run_id, m.out_id, m.thread_id, status,
                         json.dumps(asdict(m), ensure_ascii=False)))
        if status == "sent":
            self.db.execute("insert into messages(run_id,thread_id,direction,msg_id,ts,body) "
                            "values(?,?,?,?,?,?)",
                            (self.run_id, m.thread_id, "out", m.out_id, ts,
                             json.dumps(asdict(m), ensure_ascii=False)))
        self.db.commit()

    def add_outbound_blocked(self, b: dict) -> None:
        self.db.execute("insert or replace into outbound values(?,?,?,?,?)",
                        (self.run_id, f"blocked-{b['step']}-{b['thread']}-{b['attempt']}",
                         b["thread"], "blocked", json.dumps(b, ensure_ascii=False)))
        self.db.commit()

    def add_quote_line(self, q: QuoteLine, thread_id: str) -> None:
        self.db.execute("insert or replace into quote_lines values(?,?,?,?,?)",
                        (self.run_id, q.quote_line_id, thread_id, q.supplier_id,
                         json.dumps(asdict(q), ensure_ascii=False)))
        self.db.commit()

    def add_decision(self, d: Decision) -> None:
        self.db.execute("insert into decisions(run_id,thread_id,action,reason,rules,body) "
                        "values(?,?,?,?,?,?)",
                        (self.run_id, d.thread_id, d.action, d.reason, ",".join(d.rules),
                         json.dumps(asdict(d), ensure_ascii=False)))
        self.db.commit()

    def audit(self, ev: AuditEvent) -> None:
        self.db.execute("insert into audit(run_id,step,ts,actor,tool,policy,body) "
                        "values(?,?,?,?,?,?,?)",
                        (self.run_id, ev.step, ev.ts, ev.actor, ev.tool, ev.policy,
                         json.dumps(asdict(ev), ensure_ascii=False)))
        self.db.commit()

    # ---- approval gate (the UI writes `approvals`; the agent only reads it)
    def approval(self, ref: str) -> str | None:
        r = self.db.execute("select decision from approvals where run_id=? and ref=?",
                            (self.run_id, ref)).fetchone()
        return r[0] if r else None

    def wait_approval(self, ref: str, timeout_s: float = 900, poll_s: float = 1.0) -> str | None:
        import time

        end = time.time() + timeout_s
        while time.time() < end:
            d = self.approval(ref)
            if d in ("approve", "reject"):
                return d
            time.sleep(poll_s)
        return None

    # ---- a judge playing a supplier through the UI
    def take_human_inbound(self, thread_id: str) -> list[dict]:
        cur = self.db.execute("select id, text, ts from human_inbound where run_id=? and "
                              "thread_id=? and consumed=0 order by id", (self.run_id, thread_id))
        rows = [{"id": i, "text": t, "ts": ts} for i, t, ts in cur.fetchall()]
        for r in rows:
            self.db.execute("update human_inbound set consumed=1 where id=?", (r["id"],))
        self.db.commit()
        return rows

    def has_human_inbound(self, thread_id: str) -> bool:
        return bool(self.db.execute("select 1 from human_inbound where run_id=? and thread_id=? "
                                    "and consumed=0", (self.run_id, thread_id)).fetchone())

    # ---- reads
    def rows(self, table: str, **where) -> list[dict]:
        assert table in {"messages", "quote_lines", "decisions", "outbound", "audit", "threads",
                         "approvals", "human_inbound"}
        cond = " and ".join(f"{k}=?" for k in ("run_id", *where))
        cur = self.db.execute(f"select * from {table} where {cond} order by rowid",
                              (self.run_id, *where.values()))
        cols = [c[0] for c in cur.description]
        return [dict(zip(cols, r, strict=True)) for r in cur.fetchall()]

    def export_audit_jsonl(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w") as f:
            for r in self.rows("audit"):
                f.write(r["body"] + "\n")
