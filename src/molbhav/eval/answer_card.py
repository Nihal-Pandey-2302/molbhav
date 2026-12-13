"""FE11: the answer card for mentors' questions: turns, messages and seconds per supplier conversation
and per session (p50/p90), and the named limits that bound them. Generated from measured runs only:

* live sessions (`<live root>/*/run.db`, events message_in / message_out / timings; sessions with at least
  one timings event; scripted, API-simulated and real-SIE sessions are all included and labelled by engine
  where the run's request says so),
* batch runs under bench/results (`run.json` + `transcript.jsonl`; seconds are the session's wall time,
  which includes the simulated suppliers' replies).
Limits are read from `molbhav.agent.live.settings.DEFAULTS` and the engine's constants, not typed here.

    molbhav eval answer-card --out bench/results/answer-card-<date> [--batch g3-full ...]"""

from __future__ import annotations

import csv
import json
import sqlite3
from datetime import datetime
from pathlib import Path

from molbhav.eval import spend

ROOT = Path(__file__).resolve().parents[3]


def pct(xs: list[float], q: float) -> float:
    xs = sorted(xs)
    if not xs:
        return float("nan")
    i = (len(xs) - 1) * q
    lo, hi = int(i), min(int(i) + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (i - lo)


def _t(s: str) -> float:
    return datetime.fromisoformat(s).timestamp()


def live_sessions(root: Path | None = None) -> tuple[list[dict], list[dict]]:
    """(sessions, conversations) from every live run.db with timings."""
    root = root or spend.live_root()
    sess, convs = [], []
    for db in sorted(root.glob("*/run.db")):
        try:
            c = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
            ev = c.execute("select ts, kind, thread_id, body from events order by id").fetchall()
        except sqlite3.Error:
            continue
        if not any(k == "timings" for _, k, _, _ in ev):
            continue
        by: dict[str, dict] = {}
        for ts, kind, tid, body in ev:
            if not tid:
                continue
            d = by.setdefault(tid, {"in": 0, "out": 0, "t0": _t(ts), "t1": _t(ts), "turn_s": []})
            d["t1"] = _t(ts)
            if kind == "message_in":
                d["in"] += 1
            elif kind == "message_out":
                try:
                    st = json.loads(body).get("status")
                except (ValueError, TypeError):
                    st = None
                if st == "sent":
                    d["out"] += 1
            elif kind == "timings":
                try:
                    d["turn_s"].append(float(json.loads(body)["turn_s"]))
                except (ValueError, KeyError, TypeError):
                    pass
        for tid, d in by.items():
            convs.append(
                {
                    "run": db.parent.name,
                    "thread": tid,
                    "turns": d["in"],
                    "messages_out": d["out"],
                    "seconds": round(d["t1"] - d["t0"], 1),
                }
            )
        t0 = min(d["t0"] for d in by.values())
        t1 = max(d["t1"] for d in by.values())
        sess.append(
            {
                "run": db.parent.name,
                "suppliers": len(by),
                "turns": sum(d["in"] for d in by.values()),
                "messages_out": sum(d["out"] for d in by.values()),
                "seconds": round(t1 - t0, 1),
                "turn_s": [x for d in by.values() for x in d["turn_s"]],
            }
        )
    return sess, convs


def batch(run_id: str) -> tuple[list[dict], list[dict]]:
    sess, convs = [], []
    for rj in sorted((ROOT / "bench" / "results" / run_id).glob("*/run.json")):
        r = json.loads(rj.read_text())
        tp = rj.parent / "transcript.jsonl"
        if not tp.exists() or r.get("error"):
            continue
        by: dict[str, dict] = {}
        for ln in tp.read_text().splitlines():
            x = json.loads(ln)
            if x.get("dir") not in ("in", "out"):
                continue
            d = by.setdefault(x["thread_id"], {"in": 0, "out": 0, "counters": 0})
            if x["dir"] == "in":
                d["in"] += 1
            elif str(x.get("sent")) != "False":
                d["out"] += 1
                d["counters"] += x.get("purpose") == "counter"
        for tid, d in by.items():
            convs.append(
                {
                    "run": run_id,
                    "thread": tid,
                    "turns": d["in"],
                    "messages_out": d["out"],
                    "counters": d["counters"],
                    "seconds": None,
                }
            )
        sess.append(
            {
                "run": run_id,
                "scenario": rj.parent.name,
                "suppliers": len(by),
                "turns": sum(d["in"] for d in by.values()),
                "messages_out": sum(d["out"] for d in by.values()),
                "seconds": r.get("wall_s"),
                "max_counters": max((d["counters"] for d in by.values()), default=0),
            }
        )
    return sess, convs


def _row(name: str, xs: list[float]) -> str:
    xs = [x for x in xs if x is not None]
    if not xs:
        return f"| {name} | n/a | | | |"
    return f"| {name} | {len(xs)} | {pct(xs, 0.5):.1f} | {pct(xs, 0.9):.1f} | {max(xs):.1f} |"


def limits() -> list[tuple[str, str, str]]:
    from molbhav.agent.live.settings import DEFAULTS
    from molbhav.negotiate import engine, run

    rows = [
        (
            "max_rounds",
            str(DEFAULTS["max_rounds"]),
            "counters we send one supplier before accept or decline",
        ),
        (
            "max_turns_run",
            str(DEFAULTS["max_turns_run"]),
            "supplier replies handled in one session",
        ),
        (
            "max_messages_thread",
            str(DEFAULTS["max_messages_thread"]),
            "messages we send in one conversation (None = no cap)",
        ),
        (
            "max_messages_run",
            str(DEFAULTS["max_messages_run"]),
            "messages we send in one session (None = no cap)",
        ),
        (
            "turn_s / run_s",
            f"{DEFAULTS['turn_s']} / {DEFAULTS['run_s']}",
            "seconds a turn / the session may take (flagged; None = unlimited)",
        ),
        ("MAX_ASKS", str(engine.MAX_ASKS), "clarifying questions per supplier"),
        (
            "MAX_REDRAFTS",
            str(engine.MAX_REDRAFTS),
            "redrafts when the claim check blocks a message",
        ),
        ("batch MAX_TURNS", str(run.MAX_TURNS), "turn cap of the batch runner"),
        (
            "answer_wait_s",
            str(DEFAULTS["answer_wait_s"]),
            "seconds approval waits for a supplier who owes an answer",
        ),
        (
            "approval_timeout_s",
            str(DEFAULTS["approval_timeout_s"]),
            "seconds the owner has to approve",
        ),
    ]
    return rows


def run_card(out: Path, batches: list[str]) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    ls, lc = live_sessions()
    L = [
        "# Answer card: turns, messages, seconds, and the limits that bound them",
        "",
        (
            "Generated by `molbhav.eval.answer_card`; do not edit. Per-session and per-conversation tables are in "
            "`sessions.csv` and `conversations.csv` beside this file."
        ),
        "",
        (
            "Live rows pool every session in the live directory, development and debugging runs included; "
            "seconds there are first to last event, so they include waits (a human supplier, the owner's "
            "approval, a busy local SIE) and are not the worker's processing time; use the turn row for that."
        ),
        "",
        f"## Live sessions ({len(ls)} sessions with timings, {len(lc)} supplier conversations)",
        "",
        "| quantity | n | p50 | p90 | max |",
        "|---|---|---|---|---|",
        _row("turns per conversation (supplier replies)", [c["turns"] for c in lc]),
        _row("messages we send per conversation", [c["messages_out"] for c in lc]),
        _row("seconds per conversation (first to last event)", [c["seconds"] for c in lc]),
        _row("turns per session", [s["turns"] for s in ls]),
        _row("messages we send per session", [s["messages_out"] for s in ls]),
        _row("seconds per session (first to last event)", [s["seconds"] for s in ls]),
        _row(
            "seconds per turn (read to guard, the worker's own timings)",
            [x for s in ls for x in s["turn_s"]],
        ),
        "",
    ]
    allsess, allconv = [dict(s, source="live") for s in ls], [dict(c, source="live") for c in lc]
    for b in batches:
        bs, bc = batch(b)
        allsess += [dict(s, source="batch") for s in bs]
        allconv += [dict(c, source="batch") for c in bc]
        L += [
            f"## Batch run `{b}` ({len(bs)} scenarios, {len(bc)} conversations; seconds include the simulators)",
            "",
            "| quantity | n | p50 | p90 | max |",
            "|---|---|---|---|---|",
            _row("turns per conversation", [c["turns"] for c in bc]),
            _row("messages we send per conversation", [c["messages_out"] for c in bc]),
            _row("counters per conversation", [c["counters"] for c in bc]),
            _row("turns per session", [s["turns"] for s in bs]),
            _row("messages we send per session", [s["messages_out"] for s in bs]),
            _row("seconds per session (wall)", [s["seconds"] for s in bs]),
            "",
        ]
    L += ["## Named limits", "", "| rule | value | what it bounds |", "|---|---|---|"]
    L += [f"| `{a}` | {b} | {c} |" for a, b, c in limits()]
    (out / "SUMMARY.md").write_text("\n".join(L) + "\n")
    for name, rows in (("sessions", allsess), ("conversations", allconv)):
        keys = sorted({k for r in rows for k in r if k != "turn_s"})
        with (out / f"{name}.csv").open("w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=keys, extrasaction="ignore")
            w.writeheader()
            w.writerows(rows)
    return out / "SUMMARY.md"
