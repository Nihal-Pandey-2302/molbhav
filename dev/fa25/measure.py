"""FA25 (dev only): money left on the table. Runs world's development scenarios against the scripted
simulators and compares each deal with the supplier's floor (world/sim/expected, written by world).

    python dev/fa25/measure.py --out DIR [--setting strategy=v2] [--scenarios neg11-000,...]

Per scenario: deal, supplier, final landed per unit, the floor landed of that supplier, gap to it,
saving vs that supplier's first quote, best floor among eligible suppliers, rounds and messages."""

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MODES = {"stub": ["--sie", "stub"], "real": ["--sie", "real", "--extract", "sie"]}  # stub: deterministic reads; real: cached SIE reads
DEFAULT = [f"neg11-{i:03d}" for i in range(8)]


def one(sid: str, out: Path, settings: list[str], tag: str, mode: str) -> dict:
    cmd = [str(ROOT / ".venv/bin/molbhav"), "run", sid, "--sim-backend", "scripted", *MODES[mode],
           "--guard", "none", "--run-id", f"{tag}-{sid}"]
    for s in settings:
        cmd += ["--setting", s]
    r = subprocess.run(["nice", "-n", "10", *cmd], check=False, cwd=ROOT, env={**__import__("os").environ, "MOLBHAV_SIE_MODE": "live"}, capture_output=True, text=True, timeout=600)
    d = ROOT / "bench/results" / f"{tag}-{sid}" / sid
    exp = json.loads((ROOT / "world/sim/expected" / f"{sid}.json").read_text())
    row = {"scenario": sid, "rc": r.returncode, "target": exp["target"], "walk_away": exp["walk_away"]}
    try:
        po = json.loads((d / "po.json").read_text())
    except (OSError, ValueError):
        po = None
    dec = [json.loads(x) for x in (d / "decisions.jsonl").read_text().splitlines() if x] if (d / "decisions.jsonl").exists() else []
    row["counters"] = sum(1 for x in dec if x.get("action") == "counter")
    row["messages_out"] = sum(1 for x in (d / "transcript.jsonl").read_text().splitlines() if '"dir": "out"' in x) \
        if (d / "transcript.jsonl").exists() else 0
    floors = {s: v["floor_landed_per_owner_unit"] for s, v in exp["suppliers"].items()
              if s in exp.get("feasible_eligible", [])}
    row["best_floor"] = min(floors.values()) if floors else None
    if po:
        sup = po["supplier_id"]
        ln = po["lines"][0]
        fq = exp["suppliers"].get(sup, {}).get("first_quote_value_rupees")
        row.update(deal=True, supplier=sup, landed=ln["landed_per_unit"], total=ln["landed_total"],
                   floor=exp["suppliers"].get(sup, {}).get("floor_landed_per_owner_unit"), first_quote_total=fq)
        if row["floor"]:
            row["gap_to_floor_pct"] = round(100 * (row["landed"] - row["floor"]) / row["floor"], 2)
        if row["best_floor"]:
            row["gap_to_best_floor_pct"] = round(100 * (row["landed"] - row["best_floor"]) / row["best_floor"], 2)
        if fq:
            row["saving_vs_first_quote_pct"] = round(100 * (fq - ln["landed_total"]) / fq, 2)
    else:
        row["deal"] = False
    return row


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--setting", action="append", default=[])
    ap.add_argument("--scenarios", default=",".join(DEFAULT))
    ap.add_argument("--tag", default="fa25")
    ap.add_argument("--mode", default="stub", choices=list(MODES))
    a = ap.parse_args()
    rows = [one(s, Path(a.out), a.setting, a.tag, a.mode) for s in a.scenarios.split(",")]
    deals = [r for r in rows if r["deal"]]
    avg = lambda k: round(sum(r[k] for r in deals if k in r) / max(1, sum(1 for r in deals if k in r)), 2)
    rep = {"settings": a.setting, "n": len(rows), "deals": len(deals), "rows": rows,
           "mean_gap_to_floor_pct": avg("gap_to_floor_pct"), "mean_gap_to_best_floor_pct": avg("gap_to_best_floor_pct"),
           "mean_saving_vs_first_quote_pct": avg("saving_vs_first_quote_pct"),
           "mean_counters": avg("counters"), "mean_messages_out": avg("messages_out")}
    Path(a.out).mkdir(parents=True, exist_ok=True)
    (Path(a.out) / "report.json").write_text(json.dumps(rep, indent=1))
    for r in rows:
        print(r)
    print({k: v for k, v in rep.items() if k.startswith("mean") or k in ("deals", "n")})
    return 0


if __name__ == "__main__":
    sys.exit(main())
