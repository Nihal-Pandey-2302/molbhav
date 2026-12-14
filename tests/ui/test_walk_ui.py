"""FH30: a supplier who walked away, and an order withdrawn while it waited, as the view carries them."""

from __future__ import annotations

import json
import sqlite3

from molbhav.ui import data


def _db(rows):
    c = sqlite3.connect(":memory:")
    c.execute("create table events(id integer primary key, ts text, kind text, thread_id text, supplier_id text, "
              "ref text, body text)")
    c.executemany("insert into events(ts, kind, thread_id, supplier_id, ref, body) values(?,?,?,?,?,?)",
                  [(ts, k, t, s, r, json.dumps(b)) for ts, k, t, s, r, b in rows])
    return c


def test_walks_and_withdrawal_reasons_come_from_the_agents_events():
    c = _db([("t1", "supplier_walked", "r-S01", "S01", "", {"text": "Shree Ganesh walked away (…).", "kind": "walked"}),
             ("t1", "decision", "", "S01", "r-po1", {"action": "po_withdrawn", "reason": "the supplier withdrew"}),
             ("t2", "decision", "r-S02", "S02", "r-po2", {"action": "po_withdrawn",
                                                         "reason": "the owner stopped this supplier"}),
             ("t3", "supplier_walked", "r-S03", "S03", "", {"text": "x", "kind": "refuse"}),
             ("t4", "thread_resumed", "r-S03", "S03", "", {"by": "owner"})])
    ex = data._live_extras(c, None)
    assert ex["walks"]["r-S01"] == {"ts": "t1", "text": "Shree Ganesh walked away (…).", "kind": "walked"}
    assert ex["withdrawn"]["r-po1"]["reason"] == "the supplier withdrew"
    assert ex["withdrawn"]["r-po2"]["reason"] == "the owner stopped this supplier"
    assert ex["resumed"]["r-S03"] == "t4"  # reopened after the walk: the view drops the walk for S03
