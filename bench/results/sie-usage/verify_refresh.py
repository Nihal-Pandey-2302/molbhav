"""Usage: python bench/results/sie-usage/verify_refresh.py [BASE [TARGET]] (git refs; TARGET
defaults to the working tree).

Compare every changed SUMMARY.md / summary.json with its committed version (git HEAD):
judged content must be identical; only the SIE calls header/cells and the SIE note may differ."""

import json
import subprocess
import sys

BASE = sys.argv[1] if len(sys.argv) > 1 else "HEAD"
TARGET = sys.argv[2] if len(sys.argv) > 2 else None  # None: the working tree


def head(p):
    return subprocess.run(
        ["git", "show", f"{BASE}:{p}"], capture_output=True, text=True, check=True
    ).stdout


def now(p):
    if TARGET is None:
        return open(p).read()
    return subprocess.run(
        ["git", "show", f"{TARGET}:{p}"], capture_output=True, text=True, check=True
    ).stdout


def strip(o):
    if isinstance(o, dict):
        return {k: strip(v) for k, v in o.items() if k not in ("sie_calls", "sie_calls_source")}
    if isinstance(o, list):
        return [strip(x) for x in o]
    return o


rng = [BASE] if TARGET is None else [BASE, TARGET]
changed = subprocess.run(
    [
        "git",
        "diff",
        "--name-only",
        *rng,
        "--",
        "bench/results/*/SUMMARY.md",
        "bench/results/*/summary.json",
    ],
    capture_output=True,
    text=True,
    check=False,
).stdout.split()
changed = [p for p in changed if not p.startswith("bench/results/sie-usage/")]
bad = 0
for p in changed:
    old, new = head(p), now(p)
    if p.endswith(".json"):
        ok = strip(json.loads(old)) == strip(json.loads(new))
        print(f"{'OK ' if ok else 'BAD'} {p}: judged JSON identical={ok}")
        bad += not ok
        continue
    a, b = old.splitlines(), new.splitlines()
    rem = [x for x in a if x not in b]
    add = [x for x in b if x not in a]
    probs = []
    notes = [y for y in add if y.startswith("SIE calls:")]
    if len(notes) != 1 or len(add) != len(rem) + 1 or len(b) != len(a) + 2:
        probs.append(f"unexpected line counts -{len(rem)} +{len(add)}")
    for x in rem:
        if not x.startswith("| "):
            probs.append(f"removed non-table line {x!r}")
    for y in add:
        if not (y.startswith(("| ", "SIE calls:")) or y == ""):
            probs.append(f"added unexpected line {y!r}")
    # cell-level: removed and added table rows must match except for the SIE column
    for x, y in zip(rem, [y for y in add if y.startswith("| ")]):
        cx, cy = x.split(" | "), y.split(" | ")
        diffs = [i for i, (u, v) in enumerate(zip(cx, cy)) if u != v]
        if (
            len(cx) != len(cy)
            or len(diffs) != 1
            or not (
                "SIE calls" in cx[diffs[0]] or cy[diffs[0]] in ("n/a",) or cx[diffs[0]].isdigit()
            )
        ):
            probs.append(f"row differs beyond one SIE cell: {x[:60]!r}")
    print(f"{'OK ' if not probs else 'BAD'} {p}: -{len(rem)} +{len(add)} {probs}")
    bad += bool(probs)
print(f"files checked: {len(changed)}; bad: {bad}")
sys.exit(1 if bad else 0)
