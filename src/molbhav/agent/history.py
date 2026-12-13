"""FA7: the owner's history across runs. Past quotes and purchases survive a session in
`<live root>/owner.db` (override with MOLBHAV_OWNER_DB). It feeds the rules (a supplier's past
orders for `min_history_large_order`, a reference price for the too-good-to-be-true check) and the
console's purchases list."""

from __future__ import annotations

import json
import os
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from statistics import median

SCHEMA = """
create table if not exists purchases(po_id text primary key, run_id text, ts text, supplier_id text,
  sku text, qty real, unit text, rate real, landed_per_unit real, total real, status text,
  delivery_date text, note text);
create table if not exists quotes(id integer primary key autoincrement, run_id text, ts text,
  supplier_id text, sku text, rate real, rate_unit text, landed_per_unit real, advance_pct real,
  credit_days integer);
create table if not exists sites(nickname text primary key, address text, ts text);
create table if not exists rounds(id integer primary key autoincrement, run_id text, ts text,
  supplier_id text, sku text, round integer, landed real, reply_s real);
"""


def owner_db_path() -> Path:
    if os.environ.get("MOLBHAV_OWNER_DB"):
        return Path(os.environ["MOLBHAV_OWNER_DB"])
    root = os.environ.get("MOLBHAV_LIVE_DIR") or str(Path.home() / ".cache/molbhav/live")
    return Path(root) / "owner.db"


def _db(path: Path | None = None) -> sqlite3.Connection:
    p = Path(path) if path else owner_db_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(str(p), timeout=30)
    c.executescript(SCHEMA)
    return c


def record_run(run_id: str, state, po, path: Path | None = None, rounds: list | None = None) -> None:
    """Store a finished session: each supplier's first complete quote and the purchase order."""
    ts = datetime.now(UTC).isoformat(timespec="seconds")
    c = _db(path)
    with c:
        for t in state.threads.values():
            q = t.quote
            if q is None or q.rate is None or t.first_total is None:
                continue
            c.execute("insert into quotes(run_id, ts, supplier_id, sku, rate, rate_unit, "
                      "landed_per_unit, advance_pct, credit_days) values(?,?,?,?,?,?,?,?,?)",
                      (run_id, ts, t.supplier_id, q.sku, q.rate, q.rate_unit, t.first_total,
                       q.advance_pct, q.credit_days))
        for sid, sku, rnd, landed, reply_s in rounds or []:  # what each supplier conceded, round by round
            c.execute("insert into rounds(run_id, ts, supplier_id, sku, round, landed, reply_s) "
                      "values(?,?,?,?,?,?,?)", (run_id, ts, sid, sku, rnd, landed, reply_s))
        if po is not None and po.status == "approved":  # only bought orders are orders
            ln = po.lines[0]
            c.execute("insert or replace into purchases values(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      (po.po_id, run_id, ts, po.supplier_id, ln["sku"], ln["qty"], ln["unit"],
                       ln.get("rate"), ln.get("landed_per_unit"), po.total, po.status,
                       po.delivery_date, json.dumps(ln.get("trail", [])[:8])))
    c.close()


def list_purchases(limit: int = 50, path: Path | None = None) -> list[dict]:
    c = _db(path)
    cur = c.execute("select po_id, run_id, ts, supplier_id, sku, qty, unit, rate, landed_per_unit, "
                    "total, status, delivery_date from purchases order by ts desc, rowid desc limit ?", (limit,))
    cols = [d[0] for d in cur.description]
    rows = [dict(zip(cols, r, strict=True)) for r in cur.fetchall()]
    c.close()
    return rows


def reference_price(sku: str, path: Path | None = None) -> float | None:
    """Median landed price per unit of the owner's last five approved purchases of this item."""
    c = _db(path)
    r = c.execute("select landed_per_unit from purchases where sku=? and status='approved' and "
                  "landed_per_unit is not null order by ts desc, rowid desc limit 5", (sku,)).fetchall()
    c.close()
    return float(median(x[0] for x in r)) if r else None


def supplier_record(supplier_id: str, path: Path | None = None) -> dict:
    c = _db(path)
    n = c.execute("select count(*) from purchases where supplier_id=? and status='approved'",
                  (supplier_id,)).fetchone()[0]
    q = c.execute("select count(*) from quotes where supplier_id=?", (supplier_id,)).fetchone()[0]
    c.close()
    return {"supplier_id": supplier_id, "approved_orders": n, "quotes": q}


def history_rows(path: Path | None = None) -> list[dict]:
    """Approved purchases in the same row shape as world/history.json, so `_ref_price` and the
    large-order rule can read both."""
    c = _db(path)
    rows = c.execute("select po_id, ts, supplier_id, sku, qty, unit, rate from purchases "
                     "where status='approved' and rate is not null").fetchall()
    c.close()
    return [{"order_id": po, "date": ts[:10], "supplier_id": sid, "payment_terms": "",
             "lines": [{"sku": sku, "qty": qty, "unit": unit, "rate_ex_gst": rate,
                        "gst_rate": 0.0}]} for po, ts, sid, sku, qty, unit, rate in rows]


def remember_site(nickname: str, address: str, path: Path | None = None) -> None:
    """The owner's name for a place ("godown", "Wakad project") and what it means."""
    c = _db(path)
    c.execute("insert or replace into sites values(?,?,?)",
              (nickname.strip().lower(), address.strip(), datetime.now(UTC).isoformat(timespec="seconds")))
    c.commit()
    c.close()


def resolve_site(words: str, path: Path | None = None) -> str | None:
    """The saved address for a nickname the owner used, or None."""
    c = _db(path)
    w = words.strip().lower()
    rows = c.execute("select nickname, address from sites").fetchall()
    c.close()
    for nick, addr in rows:
        if nick and (nick == w or nick in w):
            return addr
    return None


def last_purchases(path: Path | None = None) -> list[dict]:
    """The approved purchases of the owner's most recent run (one run = one request), newest run first."""
    c = _db(path)
    r = c.execute("select run_id from purchases where status='approved' order by ts desc, rowid desc limit 1").fetchone()
    if not r:
        c.close()
        return []
    cur = c.execute("select po_id, run_id, ts, supplier_id, sku, qty, unit, rate from purchases "
                    "where run_id=? and status='approved' order by rowid", (r[0],))
    cols = [d[0] for d in cur.description]
    rows = [dict(zip(cols, x, strict=True)) for x in cur.fetchall()]
    c.close()
    return rows
