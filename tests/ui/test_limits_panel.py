"""FH40: Settings and the negotiation's limits come from agent's limits_data, with the hard stop read back."""
import json
import sqlite3
from datetime import datetime

from molbhav.ui import console


def test_settings_limits_follow_saved_values(monkeypatch):
    monkeypatch.setattr(console, "get_settings", lambda: console._defaults() | {"max_rounds": 5, "run_s": 600})
    d = console.limits_info()
    by = {x["id"]: x for x in d["limits"]}
    assert by["max_rounds"]["value"] == 5 and by["run_s"]["value"] == 600
    assert all(x["on_hit"] and x["label"] for x in d["limits"]) and d["hard_stop_at"] is None
    assert {x["id"] for x in d["limits"] if x["editable"]} >= {"max_rounds", "run_s"}


def test_hard_stop_moves_when_run_s_changes():
    c = sqlite3.connect(":memory:")
    c.execute("create table events(id integer primary key autoincrement, ts text, kind text, thread_id text, "
              "supplier_id text, ref text, body text)")
    start = 1_765_000_000.0
    c.execute("insert into events(kind, body) values('limits', ?)",
              (json.dumps(console.limits_info({"run_s": 900}, start)),))
    d = console._session_limits(c, console._defaults() | {"run_s": 1200})  # owner raised it mid-run
    assert datetime.fromisoformat(d["hard_stop_at"]).timestamp() == start + 1200
    assert console._session_limits(sqlite3.connect(":memory:"), {"run_s": 900})["hard_stop_at"] is None
