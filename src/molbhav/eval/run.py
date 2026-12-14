"""`molbhav eval run`: resumable batch runner over scenarios. Calls `molbhav run` once per
scenario and config, never repeats a finished one unless asked, refuses past the spend cap, then
scores. Dev scenarios: world/scenarios/<id>/scenario.json. Hold-out: bench/holdout/<id>/ (eval only)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from molbhav.eval import score, spend

ROOT = Path(__file__).resolve().parents[3]
DEV = ROOT / "world" / "scenarios"
HOLDOUT = ROOT / "bench" / "holdout"
HOLDOUT2 = ROOT / "bench" / "holdout2"  # FE2: second hold-out, wide world (MOLBHAV_WORLD=wide)
RESULTS = ROOT / "bench" / "results"


def scenario_ids(
    split: str,
    limit: int | None = None,
    only: list[str] | None = None,
    dev: Path = DEV,
    holdout: Path = HOLDOUT,
) -> list[str]:
    base = dev if split == "dev" else (HOLDOUT2 if split == "holdout2" else holdout)
    ids = (
        sorted(p.name for p in base.iterdir() if (p / "scenario.json").exists())
        if base.exists()
        else []
    )
    if only:
        ids = [i for i in ids if i in only]
    return ids[:limit] if limit else ids


def _run(
    config: str,
    split: str,
    limit: int | None = None,
    run_id: str | None = None,
    force: bool = False,
    approve: str = "auto-deny",
    results: Path = RESULTS,
    est_per_scenario: float = 0.50,
    dev: Path = DEV,
    holdout: Path = HOLDOUT,
    only: list[str] | None = None,
    extra: list[str] | None = None,
    runner=subprocess.run,
    **score_kw,
) -> Path:
    run_id = run_id or f"{config}-{split}"
    env = None
    if (
        split == "holdout2"
    ):  # the wide world: runner subprocess and scorer both see MOLBHAV_WORLD=wide
        import os

        holdout = HOLDOUT2  # MOLBHAV_WORLD=wide is set by `run` for the duration of the call
        env = dict(os.environ)
    run_dir = results / run_id
    ids = scenario_ids(split, limit, only, dev, holdout)
    todo = [i for i in ids if force or not (run_dir / i / "run.json").exists()]
    spend.check_run(len(todo), est_per_scenario)  # raises BudgetExceeded before anything starts
    run_dir.mkdir(parents=True, exist_ok=True)
    for sid in todo:
        spend.check_run(1, est_per_scenario)
        cmd = [
            sys.executable,
            "-m",
            "molbhav.cli",
            "run",
            sid,
            "--config",
            config,
            "--approve",
            approve,
            "--run-id",
            run_id,
        ]
        cmd += extra or []
        if split in ("holdout", "holdout2"):
            cmd += ["--scenarios-dir", str(holdout)]
        r = runner(cmd, check=False, **({"env": env} if env else {}))
        rj = run_dir / sid / "run.json"
        if not rj.exists():  # crashed without a result: an error row, never dropped
            rj.parent.mkdir(parents=True, exist_ok=True)
            import json

            rj.write_text(
                json.dumps(
                    {
                        "run_id": run_id,
                        "scenario_id": sid,
                        "config": config,
                        "error": f"`molbhav run` exited {r.returncode} without run.json",
                    }
                )
            )
    if split in (
        "holdout",
        "holdout2",
    ):  # hold-out scenarios and their hidden expectations live in bench/holdout
        score_kw.setdefault("scen_dir", holdout)
        score_kw.setdefault("exp_dir", holdout / "_hidden_expected")
    score.score_dir(run_dir, **score_kw)
    return run_dir


def run(*args, **kw) -> Path:
    """`_run` with MOLBHAV_WORLD=wide scoped to the call for holdout2 (runner subprocess and scorer both see it)."""
    from molbhav.eval import envscope

    split = kw.get("split", args[1] if len(args) > 1 else None)
    with envscope.scoped({"MOLBHAV_WORLD": "wide"} if split == "holdout2" else {}):
        return _run(*args, **kw)
