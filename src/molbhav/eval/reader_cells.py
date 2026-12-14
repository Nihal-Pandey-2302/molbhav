"""Reader cell accuracy per arm: how well did the reader (SIE rules, Gemma cascade, frontier, whichever the arm used) turn
each labelled first quote of a hold-out run into typed fields? Reads the run's `quote_lines` (the ids that start with
the scenario id and supplier: the first message's lines; later revisions carry other ids and have no label) and the
scenario's `labels.json`, scores the 12 fields of `intake.cascade_eval.FIELDS` with the same comparison the cascade
measurement uses (`right` / `missed` / `wrong` / `guess`), and returns counts only: no scenario ids, items or values.
`gst_rate` is left out of FIELDS (the gold carries the catalogue rate even when the message does not state it).

An arm's figure is over all its runs; a labelled quote with no extracted line counts all its cells as missed."""

from __future__ import annotations

import json
import sqlite3
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def _pred_lines(db: Path, sid: str, sup: str) -> list[dict]:
    c = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        rows = c.execute(
            "select body from quote_lines where quote_line_id like ? order by rowid",
            (f"{sid}-{sup}-%",),
        ).fetchall()
    finally:
        c.close()
    return [json.loads(b) for (b,) in rows]


def run_cells(run_dir: Path, holdout: Path, skip: tuple[str, ...] = ()) -> Counter:
    from molbhav.intake.cascade_eval import FIELDS, errors

    tot: Counter = Counter()
    for d in sorted(p for p in run_dir.iterdir() if (p / "run.db").exists()):
        sid = d.name
        lab = holdout / sid / "labels.json"
        if sid in skip or not lab.exists():
            continue
        for item in json.loads(lab.read_text()):
            gold = item.get("lines") or []
            if not gold:
                continue
            pred = _pred_lines(d / "run.db", sid, item["supplier_id"])
            e = errors(gold, pred)
            cells = len(gold) * len(FIELDS)
            tot["cells"] += cells
            tot["quotes"] += 1
            tot["scenarios_runs"] += 0
            for k in ("missed", "wrong", "guess"):
                tot[k] += e.get(k, 0)
            tot["right"] += cells - sum(e.values())
    return tot


def arm_cells(
    root: Path, run_ids: list[str], holdout: Path | None = None, skip: tuple[str, ...] = ()
) -> Counter:
    holdout = holdout or ROOT / "bench" / "holdout2"
    tot: Counter = Counter()
    for r in run_ids:
        if (root / r).is_dir():
            tot += run_cells(root / r, holdout, skip)
    return tot


def section(root: Path, arms: dict[str, str], reps: dict[str, int], runs: list[str]) -> list[str]:
    from molbhav.eval.h2 import RETIRED

    rows = []
    for a, p in arms.items():
        ids = [f"{p}-r{k}" for k in range(1, reps.get(a, 1) + 1) if f"{p}-r{k}" in runs]
        t = arm_cells(root, ids, skip=RETIRED)
        n = t["cells"]
        rows.append(
            f"| {a} | {t['quotes']} | {n} | {t['right']} ({100 * t['right'] / n:.1f}%) | {t['missed']} | {t['wrong']} | {t['guess']} |"
            if n
            else f"| {a} | 0 | 0 | n/a | n/a | n/a | n/a |"
        )
    return [
        "## Reader cell accuracy per arm (labelled first quotes, 12 fields, `gst_rate` excluded)",
        "",
        "Counts only. `missed` = a stated field left empty, `wrong` = a different value, `guess` = a value for a field the message does not state. Same comparison as the cascade measurement (`intake.cascade_eval`).",
        "",
        "| arm | labelled quotes | cells | right | missed | wrong | guess |",
        "|---|---|---|---|---|---|---|",
        *rows,
        "",
    ]
