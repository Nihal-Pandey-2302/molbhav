"""WhatsApp bridge for human suppliers: one more client of the live store, no engine change.

The engine already writes every message it really sent (after the claim check, the owner's stop and the message
caps) as an `outbound` row with status 'sent' and a `messages` row, and reads a human supplier's replies from the
`human_inbound` table. The bridge only moves messages between that store and WhatsApp:

    out:  outbound rows with status 'sent' for a supplier in MOLBHAV_WA_DIRECTORY  ->  WhatsAppCloud.send
    in:   the webhook route (ship's server) writes human_inbound via ui.data.say; the bridge never writes it.

Rules: only status 'sent' goes out (held, awaiting_approval and blocked rows never); nothing goes twice, also across
restarts (a bridge-owned ledger in `<run dir>/wa_bridge.db`, a row is claimed 'sending' before the call, so a crash
in between is shown as 'unknown' and never resent); off unless MOLBHAV_WA_ENABLED=1 and fully configured; text
only inside the 24 h window after the phone's last message, otherwise one template per thread and the text waits.
"""

from __future__ import annotations

import json
import os
import sqlite3
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from molbhav.world.transport.whatsapp import WhatsAppCloud

WINDOW = timedelta(hours=24)
LEDGER = "create table if not exists wa_out(out_id text primary key, thread_id text, supplier_id text, " \
         "state text, external_id text, reason text, ts text)"
TEMPLATE_KEY = "template:"  # ledger row id for a thread's window-opening template


@dataclass
class Report:
    sent: int = 0
    waiting: int = 0
    templates: int = 0
    failed: int = 0
    skipped: int = 0


def _now() -> datetime:
    return datetime.now(UTC)


def _parse(ts: str | None) -> datetime | None:
    try:
        d = datetime.fromisoformat(ts or "")
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=UTC)


class Bridge:
    def __init__(self, run_db: Path, wa: WhatsAppCloud, run_id: str | None = None,
                 template: str = "hello_world", language: str = "en_US", now=_now):
        self.wa, self.template, self.language, self.now = wa, template, language, now
        self.db = sqlite3.connect(str(run_db), timeout=10)  # the engine's store: this side only reads
        self.db.execute("pragma query_only=1")
        self.run_id = run_id or self._only_run()
        led = Path(run_db).with_name("wa_bridge.db")
        self.led = sqlite3.connect(str(led), timeout=10, check_same_thread=False)
        self.led.execute(LEDGER)
        self.led.commit()
        live = os.environ.get("MOLBHAV_LIVE_DIR")
        self.routes = (Path(live).expanduser() if live else Path(run_db).resolve().parent.parent) / "wa-routes.json"

    def _only_run(self) -> str:
        r = self.db.execute("select run_id from sessions order by rowid desc limit 1").fetchone()
        if not r:
            raise ValueError("no session in this run.db yet")
        return r[0]

    # ------------------------------------------------------------------ reads
    def _sent(self) -> list[tuple[str, str, str, str]]:
        """(out_id, thread_id, supplier_id, text) of every outbound row with status exactly 'sent', oldest first,
        for suppliers that have a phone in the directory."""
        rows = self.db.execute("select out_id, thread_id, body from outbound where run_id=? and status='sent' "
                               "order by rowid", (self.run_id,)).fetchall()
        out = []
        for oid, tid, body in rows:
            b = json.loads(body)
            sid = b.get("supplier_id") or ""
            if sid in self.wa.directory and (b.get("text") or "").strip():
                out.append((oid, tid, sid, b["text"]))
        return out

    def _last_inbound(self, thread_id: str) -> datetime | None:
        try:
            r = self.db.execute("select max(ts) from human_inbound where run_id=? and thread_id=?",
                                (self.run_id, thread_id)).fetchone()
        except sqlite3.OperationalError:
            return None
        return _parse(r[0]) if r else None

    def _state(self, key: str) -> str | None:
        r = self.led.execute("select state from wa_out where out_id=?", (key,)).fetchone()
        return r[0] if r else None

    def _put(self, key: str, tid: str, sid: str, state: str, ext: str | None = None, why: str = "") -> None:
        self.led.execute("insert or replace into wa_out values(?,?,?,?,?,?,?)",
                         (key, tid, sid, state, ext, why, self.now().isoformat(timespec="seconds")))
        self.led.commit()

    def _route(self, sid: str, tid: str) -> None:
        """wa-routes.json {supplier: {run_id, thread_id, ts}}: which run a phone's reply belongs to (ship's webhook
        reads it). Written atomically (tmp + rename) each time something is sent to that supplier."""
        try:
            cur = json.loads(self.routes.read_text())
        except (OSError, ValueError):
            cur = {}
        cur[sid] = {"run_id": self.run_id, "thread_id": tid, "ts": self.now().isoformat(timespec="seconds")}
        tmp = self.routes.with_name(self.routes.name + ".tmp")
        tmp.write_text(json.dumps(cur, indent=1))
        os.replace(tmp, self.routes)

    # ------------------------------------------------------------------ one pass
    def step(self) -> Report:
        rep = Report()
        for oid, tid, sid, text in self._sent():
            st = self._state(oid)
            if st in ("sent", "sending", "unknown"):  # done, or a crash happened mid-call: never resend
                if st == "sending":
                    self._put(oid, tid, sid, "unknown", why="interrupted during the send; not resent")
                rep.skipped += 1
                continue
            last = self._last_inbound(tid)
            if last is None or self.now() - last > WINDOW:  # outside the 24 h window: a template only
                if self._state(TEMPLATE_KEY + tid) in (None, "failed"):
                    self._put(TEMPLATE_KEY + tid, tid, sid, "sending")
                    res = self.wa.send_template(sid, tid, self.template, self.language)
                    self._put(TEMPLATE_KEY + tid, tid, sid, "sent" if res.ok else "failed", res.external_id,
                              res.reason)
                    rep.templates += res.ok
                    if res.ok:
                        self._route(sid, tid)
                    rep.failed += not res.ok
                self._put(oid, tid, sid, "waiting", why="outside the 24 h window; sent when the phone replies")
                rep.waiting += 1
                continue
            self._put(oid, tid, sid, "sending")  # claimed before the call
            res = self.wa.send(self._msg(oid, tid, sid, text))
            if res.ok:
                self._put(oid, tid, sid, "sent", res.external_id)
                self._route(sid, tid)
                rep.sent += 1
            else:
                self._put(oid, tid, sid, "failed", why=res.reason)  # retried next pass (nothing left the machine)
                rep.failed += 1
        return rep

    @staticmethod
    def _msg(oid: str, tid: str, sid: str, text: str):
        from molbhav.contracts import OutboundMessage

        return OutboundMessage(out_id=oid, thread_id=tid, supplier_id=sid, lang="en", text=text, purpose="other")

    def states(self) -> dict:
        return {k: v for k, v in self.led.execute("select state, count(*) from wa_out group by state")}


def main(args) -> int:
    wa = WhatsAppCloud.from_env()
    if wa is None:
        print("WhatsApp is off: set MOLBHAV_WA_ENABLED=1 and every MOLBHAV_WA_* key in .env (docs/whatsapp-setup.md).")
        return 2
    db = Path(args.db) if args.db else None
    if db is None:
        from molbhav.ui import console

        db = console.live_db(args.run)
    if db is None or not Path(db).exists():
        print(f"no run.db for run {args.run}")
        return 2
    b = Bridge(db, wa, args.run)
    print(f"WhatsApp bridge on run {b.run_id}: suppliers {sorted(wa.directory)} (Ctrl-C to stop)", flush=True)
    while True:
        r = b.step()
        if r.sent or r.templates or r.failed:
            print(f"sent {r.sent}, templates {r.templates}, failed {r.failed}, waiting {r.waiting}", flush=True)
        if args.once:
            return 0
        time.sleep(args.interval)


def register(sub) -> None:
    p = sub.add_parser("wa-bridge", help="send a live run's sent messages to mapped suppliers on WhatsApp (off by default)")
    p.add_argument("--run", required=True)
    p.add_argument("--db", help="a run.db path (default: the live run's)")
    p.add_argument("--interval", type=float, default=2.5)
    p.add_argument("--once", action="store_true")
    p.set_defaults(func=main)
