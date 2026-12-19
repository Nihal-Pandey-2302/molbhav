"""FS46: field accuracy by language x kind x field on eval's stored cascade predictions (`today` = the final cascade), the worst cells
with n, and every wrong value (label vs prediction) so each cell's cause can be classified. `python -m molbhav.intake.cells [--src DIR]`
-> bench/results/cells-<date>/{cells.json,SUMMARY.md}. Reads files only: no SIE, no spend."""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path

SRC = "bench/results/cascade-eval-final-2026-12-14"


def cells(rows: list[dict], key: str = "today") -> dict:
    out: dict = defaultdict(lambda: {"n": 0, "right": 0, "bad": []})
    for r in rows:
        if r.get("error"):
            continue
        for f, vs in (r[key].get("fields") or {}).items():
            for v in vs:
                c = out[(r["lang"], r["kind"], f)]
                c["n"] += 1
                c["right"] += v == "right"
                if v != "right":
                    c["bad"].append({"input": r["input_id"], "verdict": v})
    return out


def worst(c: dict, min_n: int = 5, k: int = 5) -> list:
    return sorted((x for x in c.items() if x[1]["n"] >= min_n), key=lambda kv: (kv[1]["right"] / kv[1]["n"], -kv[1]["n"]))[:k]


def main(argv: list[str]) -> None:
    src = Path(argv[argv.index("--src") + 1]) if "--src" in argv else Path(SRC)
    rows = [json.loads(line) for line in open(src / "results.jsonl")]  # noqa: SIM115 CI lint: behaviour-neutral, 2026-12-19
    c = cells(rows, "cascade" if "--key" not in argv else argv[argv.index("--key") + 1])
    w = worst(c, k=12)
    d = Path(f"bench/results/cells-{date.today().isoformat()}")
    d.mkdir(parents=True, exist_ok=True)
    (d / "cells.json").write_text(json.dumps({"|".join(k): {"n": v["n"], "right": v["right"], "acc": round(v["right"] / v["n"], 3), "bad": v["bad"]} for k, v in c.items()}, indent=1, ensure_ascii=False))
    for k, v in w:
        print("|".join(k), f"{v['right']}/{v['n']}", f"{v['right'] / v['n']:.2f}")


if __name__ == "__main__":
    main(sys.argv[1:])
