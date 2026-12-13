"""FE2 runner: the second hold-out (bench/holdout2, wide world) through a pinned git worktree.

`molbhav run` looks scenarios up under world/scenarios only, so (as g3 did) the hold-out scenarios are linked
into a throwaway worktree of the pinned commit; results, caches and the hold-out itself are symlinks to the
main tree. One call runs one config for `repeats` repetitions (run ids `h2-<config>-r<k>`), resumable: a
scenario with a run.json is not run again. Everything is scored by `eval run` (the common judge, wide world).

    molbhav eval h2-run --configs live all-sie --only <ids|first N> --repeats 1 [--sha <commit>] [--tag pilot]
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from molbhav.eval import g3, run

ROOT = Path(__file__).resolve().parents[3]
HO2 = ROOT / "bench" / "holdout2"
EXTRA = {  # per config: extra `molbhav run` flags; the simulator is claude -p (Haiku-class), as in g3
    "full": g3.EXTRA,
    "baseline": g3.EXTRA,
    "no_sie": g3.EXTRA,
    "live": "--sim-backend claude-cli --llm claude-cli",
    "all-sie": "--sim-backend claude-cli",
}


def worktree(sha: str, ids: list[str]) -> Path:
    wt = ROOT / "bench" / "cache" / f"wt-h2-{sha}"
    if not wt.exists():
        r = subprocess.run(
            ["git", "worktree", "add", "--detach", str(wt), sha],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        if r.returncode:
            raise RuntimeError("git worktree add failed: " + r.stderr.strip()[:200])
    for link, target in (
        (wt / "bench" / "results", ROOT / "bench" / "results"),
        (wt / "bench" / "cache", ROOT / "bench" / "cache"),
        (wt / "bench" / "holdout2", HO2),
    ):
        if link.is_symlink():
            link.unlink()
        elif link.exists():
            import shutil

            shutil.rmtree(link)
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(target)
    for i in ids:
        link = wt / "world" / "scenarios" / i
        if not (link.is_symlink() or link.exists()):
            link.symlink_to(HO2 / i)
    return wt


def go(
    configs: list[str],
    only: list[str] | None,
    first: int | None,
    repeats: int,
    sha: str | None,
    tag: str = "",
    runner=subprocess.run,
) -> dict:
    ids = g3.holdout_ids(HO2)
    if only:
        ids = [i for i in ids if i in only]
    if first:
        ids = ids[:first]
    sha = sha or g3._git(ROOT, "rev-parse", "--short", "HEAD")
    wt = worktree(sha, ids)
    env = {
        **os.environ,
        "PYTHONPATH": str(wt / "src"),
        "MOLBHAV_WORLD": "wide",
        "MOLBHAV_READ_CACHE": str(ROOT / "bench" / "cache" / "reads"),
        "MOLBHAV_SPEND_LEDGER": str(ROOT / "bench" / "spend.jsonl"),
    }
    py = str(ROOT / ".venv" / "bin" / "python")
    out = {"sha": sha, "worktree": str(wt), "scenarios": ids, "runs": {}}
    for c in configs:
        for k in range(1, repeats + 1):
            rid = f"h2{tag}-{c}-r{k}"
            (run.RESULTS / rid).mkdir(parents=True, exist_ok=True)
            (run.RESULTS / rid / "PINNED_SHA").write_text(sha + "\n")
            cmd = [
                py,
                "-m",
                "molbhav.cli",
                "eval",
                "run",
                "--config",
                c,
                "--split",
                "holdout2",
                "--run-id",
                rid,
                "--est-per-scenario",
                "0",
                "--only",
                ",".join(ids),
                "--extra",
                EXTRA[c],
            ]
            r = runner(cmd, cwd=wt, env=env, check=False)
            out["runs"][rid] = {
                "exit": r.returncode,
                "summary": str(run.RESULTS / rid / "SUMMARY.md"),
            }
    return out
