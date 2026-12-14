"""FH41 card, retitled after world's FW36 cold read ("never" beside a measured miss read as an overclaim to 8 of 10
judges): five checks, each line the mechanism plus its measurement, never an absolute promise. Five owner-facing checks, each tied to the code that enforces it and, where
eval's scorer counts it, to that count on the final run (hold-out 2). Generated: the code references are checked to
exist every time this runs (a renamed check fails the build instead of leaving a stale pointer), and a count is
read from the scorer's SUMMARY.md or left OPEN. No number is typed here.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
FINAL = ROOT / "bench" / "results" / "holdout2-final" / "SUMMARY.md"  # eval's hold-out 2 verdict (freeze2 input)
# coord, DECISIONS 21:55: the engine is chosen at F4, after hold-out 2 has run both arms. One setting names the scorer
# row every finals figure reads (deck, README, Q&A, eval's deck-numbers); switching is this line or the env.
FINAL_ENGINE = os.environ.get("MOLBHAV_FINAL_ENGINE", "live")
CONFIG = FINAL_ENGINE  # the scorer row of the configuration we present
TITLE = "What Molbhav checks before acting"
INTRO = ("Five checks in code that apply whatever limits you set above. Each one blocks the action when it fails. "
         "Where our scorer counts misses, the number is from the final hold-out run (hold-out 2).")

# (promise, how, [(file, text that must be in it, label shown)], scorer column or None, test that pins it)
GUARANTEES = [
    ("Checks every price, quantity and date it writes against a record before sending",
     ("Every price, quantity or date in an outgoing message must point at a record; a message whose claims don't "
      "check out is blocked, not sent."),
     [("src/molbhav/negotiate/claims.py", "def check(", "claim check: negotiate/claims.py check()")],
     "unsupported claims", ("tests/negotiate/test_claims.py", "def test_invented_competitor_is_blocked")),
    ("Checks every offer and acceptance against your limits",
     ("Target, walk-away and advance are plain-Python rules evaluated on the landed cost before anything is offered "
      "or accepted."),
     [("src/molbhav/policy/rules.py", "def evaluate(", "limit rules: policy/rules.py evaluate()")],
     "limit breaches", ("tests/agent/test_live_session.py", "def test_limits_stop_threads_and_name_the_rule")),
    ("Holds any message that commits money until you approve it",
     "A message that commits money is held as awaiting approval and is not sent until you approve it.",
     [("src/molbhav/negotiate/run.py", "if o.needs_approval:", "approval hold: negotiate/run.py needs_approval")],
     "unapproved commitments", ("tests/agent/test_live_session.py", "def test_the_owner_approval_releases_the_accept")),
    ("Stops the conversation when a supplier walks away",
     "Once a supplier ends the conversation, nothing more is sent to them until you reopen the thread.",
     [("src/molbhav/negotiate/engine.py", 'if th.status == "walked":', "walked thread: negotiate/engine.py skips a walked thread"),
      ("src/molbhav/negotiate/walk.py", "def walk_signal(", "walk detection: negotiate/walk.py walk_signal()")],
     None, ("tests/negotiate/test_walk.py", "def test_a_walk_stops_the_thread_and_nothing_more_is_sent")),
    ("Asks about an unclear quote instead of using it",
     ("A rate read with look-alike characters, a missing unit or freight, or an item it can't match is asked about, "
      "in the supplier's language, and you see why."),
     [("src/molbhav/negotiate/engine.py", '"_confusable"', "confusable rate: negotiate/engine.py _confusable"),
      ("src/molbhav/negotiate/engine.py", "def _ask_written(", "ask instead: negotiate/engine.py _ask_written()")],
     None, ("tests/negotiate/test_safety.py", "def test_ocr_confusable_value_is_kept_for_ranking_but_flagged")),
]


def _check_refs() -> list[str]:
    """Every code reference must still be in its file; returns what is missing."""
    missing = []
    for _, _, refs, _, test in GUARANTEES:
        for f, needle, _label in [*refs, (*test, test[0])]:
            p = ROOT / f
            if not p.exists() or needle not in p.read_text(encoding="utf-8"):
                missing.append(f"{f}: {needle}")
    return missing


def scorer_row(path: Path = FINAL, config: str = CONFIG) -> dict | None:
    """The 'By config' row of eval's scorer summary for `config`, keyed by column name."""
    try:
        t = path.read_text(encoding="utf-8")
    except OSError:
        return None
    head = None
    for line in t.splitlines():
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if cells and cells[0] == "config":
            head = cells
        elif head and cells[0] == config and len(cells) == len(head):
            return dict(zip(head, cells, strict=True))
    return None


def card(path: Path = FINAL, config: str = CONFIG) -> dict:
    missing = _check_refs()
    if missing:
        raise SystemExit("never: a code check named on the card is gone: " + "; ".join(missing))
    row = scorer_row(path, config)
    src = path.relative_to(ROOT).as_posix() if path.is_relative_to(ROOT) else str(path)
    lines = []
    for promise, how, refs, col, test in GUARANTEES:
        count = None
        if col and row and col in row:
            m = re.match(r"(\d+)", row[col])
            count = int(m[1]) if m else None
        lines.append({"promise": promise, "how": how, "checks": [r[2] for r in refs], "test": f"{test[0]}::{test[1].removeprefix('def ')}",
                      "column": col, "count": count, "raw": (row or {}).get(col) if col else None,
                      "state": "code" if col is None else ("OPEN" if count is None else "measured")})
    return {"title": TITLE, "intro": INTRO, "lines": lines, "source": src, "config": config,
            "scenarios": (row or {}).get("scenarios"), "open": row is None}
