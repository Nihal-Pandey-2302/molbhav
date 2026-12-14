"""FE2 runner: the second hold-out (bench/holdout2, wide world) through a pinned git worktree.

`molbhav run` looks scenarios up under world/scenarios only, so (as g3 did) the hold-out scenarios are linked
into a throwaway worktree of the pinned commit; results, caches and the hold-out itself are symlinks to the
main tree. One call runs one config for `repeats` repetitions (run ids `h2-<config>-r<k>`), resumable: a
scenario with a run.json is not run again. Everything is scored by `eval run` (the common judge, wide world).

    molbhav eval h2-run --configs live all-sie --only <ids|first N> --repeats 1 [--sha <commit>] [--tag pilot]
"""

from __future__ import annotations

import hashlib
import os
import re
import subprocess
from pathlib import Path

from molbhav.eval import g3, run

ROOT = Path(__file__).resolve().parents[3]
HO2 = ROOT / "bench" / "holdout2"
LIVE_ARMS = ("live", "all-sie")  # read through Serverless: keys of the live route family


def read_cache_for(config: str, split: str = "holdout2") -> str:
    """The read-cache directory an arm uses. holdout2 has two (the route families key reads differently): reads-h2-live
    for the live and all-sie arms, reads-h2-local for full and baseline; MOLBHAV_READ_CACHE_LIVE / _LOCAL override
    the default paths. A plain MOLBHAV_READ_CACHE is ignored for holdout2 (it could point half the arms at the wrong
    family). Hold-out 1 keeps MOLBHAV_READ_CACHE or bench/cache/reads."""
    if split != "holdout2":
        return os.environ.get("MOLBHAV_READ_CACHE") or str(ROOT / "bench" / "cache" / "reads")
    if config in LIVE_ARMS:
        return os.environ.get("MOLBHAV_READ_CACHE_LIVE") or str(
            ROOT / "bench" / "cache" / "reads-h2-live"
        )
    return os.environ.get("MOLBHAV_READ_CACHE_LOCAL") or str(
        ROOT / "bench" / "cache" / "reads-h2-local"
    )


EXTRA = {  # per config: extra `molbhav run` flags; the simulator is claude -p (Haiku-class), as in g3
    "full": g3.EXTRA,
    "baseline": g3.EXTRA,
    "no_sie": g3.EXTRA,
    "live": "--sim-backend claude-cli --llm claude-cli",
    "all-sie": "--sim-backend claude-cli",
}


def worktree(sha: str, ids: list[str], split: str = "holdout2") -> Path:
    ho = ROOT / "bench" / split
    wt = ROOT / "bench" / "cache" / f"wt-{'h2' if split == 'holdout2' else 'h1'}-{sha}"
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
        (wt / "bench" / split, ho),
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
            link.symlink_to(ho / i)
    return wt


def verify_fingerprint(wt: Path) -> str:
    """Recompute sha256 of every path world's `world/results/sim-fingerprint-<sha>.txt` lists (lines `<sha256>  <path>`),
    from the pinned tree, and compare. Returns `<file>:<hash12>:verified`, `unrecorded` (no file) or `MISMATCH ...`."""
    files = sorted((wt / "world" / "results").glob("sim-fingerprint-*.txt"))
    if not files:
        return "unrecorded"
    last = "unrecorded"
    for f in reversed(files):  # newest name first; the first file that fully verifies wins
        listed = re.findall(r"^\s*([0-9a-f]{64})\s+\*?(\S+)\s*$", f.read_text(), re.MULTILINE)
        if not listed:
            last = f"MISMATCH {f.name}: no `<sha256>  <path>` lines"
            continue
        bad = []
        for want, rel in listed:
            q = wt / rel
            got = hashlib.sha256(q.read_bytes()).hexdigest() if q.is_file() else "missing"
            if got != want:
                bad.append(rel)
        if not bad:
            return f"{f.name}:{hashlib.sha256(f.read_bytes()).hexdigest()[:12]}:verified"
        last = f"MISMATCH {f.name}: {', '.join(bad[:5])}"
    return last


def go(
    configs: list[str],
    only: list[str] | None,
    first: int | None,
    repeats: int,
    sha: str | None,
    tag: str = "",
    runner=subprocess.run,
    split: str = "holdout2",
    extra: str = "",
) -> dict:
    """split: holdout2 (wide world) or holdout (the first hold-out, base world). extra: more `molbhav run`
    flags appended to the config's own (e.g. `--setting price_band=on`)."""
    if os.environ.get("MOLBHAV_CAST") or "cast" in (extra or "").replace("=", " ").split():
        raise SystemExit(
            "refusing to run: MOLBHAV_CAST / a cast setting is set (a hold-out arm must run unscripted)"
        )
    ids = g3.holdout_ids(ROOT / "bench" / split)
    if only:
        ids = [i for i in ids if i in only]
    if first:
        ids = ids[:first]
    sha = sha or g3._git(ROOT, "rev-parse", "--short", "HEAD")
    wt = worktree(sha, ids, split)
    env = {
        **os.environ,
        "PYTHONPATH": str(wt / "src"),
        "MOLBHAV_READ_CACHE": read_cache_for(
            configs[0] if configs else "full", split
        ),  # replaced per arm below
        "MOLBHAV_SPEND_LEDGER": str(ROOT / "bench" / "spend.jsonl"),
    }
    if split == "holdout2":
        env["MOLBHAV_WORLD"] = "wide"
    else:
        env.pop("MOLBHAV_WORLD", None)
    py = str(ROOT / ".venv" / "bin" / "python")
    rv = runner(
        [py, "-c", "from molbhav.intake.read import read_version; print(read_version())"],
        cwd=wt,
        env=env,
        check=False,
        capture_output=True,
        text=True,
    )
    read_version = (
        getattr(rv, "stdout", "") or ""
    ).strip() or "unknown"  # the version this sha's reader keys reads with
    sim_fp = verify_fingerprint(wt)
    if (
        split == "holdout2"
        and not sim_fp.endswith(":verified")
        and not os.environ.get("MOLBHAV_ALLOW_NO_FINGERPRINT")
    ):
        raise SystemExit(
            f"refusing to run: simulator fingerprint {sim_fp}. A hold-out 2 arm needs world's file for the pinned tree "
            "(set MOLBHAV_ALLOW_NO_FINGERPRINT=1 for a pilot or dry run; its runs are then not scored)"
        )
    out = {
        "sha": sha,
        "sim_fingerprint": sim_fp,
        "worktree": str(wt),
        "scenarios": ids,
        "runs": {},
        "read_version": read_version,
    }
    for c in configs:
        for k in range(1, repeats + 1):
            rid = f"{'h2' if split == 'holdout2' else 'h1'}{tag}-{c}-r{k}"
            (run.RESULTS / rid).mkdir(parents=True, exist_ok=True)
            (run.RESULTS / rid / "PINNED_SHA").write_text(sha + "\n")
            (run.RESULTS / rid / "READ_VERSION").write_text(read_version + "\n")
            (run.RESULTS / rid / "SIM_FINGERPRINT").write_text(sim_fp + "\n")
            cmd = [
                py,
                "-m",
                "molbhav.cli",
                "eval",
                "run",
                "--config",
                c,
                "--split",
                split,
                "--run-id",
                rid,
                "--est-per-scenario",
                "0",
                "--only",
                ",".join(ids),
                "--extra",
                (EXTRA[c] + " " + extra).strip(),
            ]
            cache = read_cache_for(c, split)
            (run.RESULTS / rid / "READ_CACHE").write_text(cache + "\n")
            r = runner(cmd, cwd=wt, env={**env, "MOLBHAV_READ_CACHE": cache}, check=False)
            out["runs"][rid] = {
                "exit": r.returncode,
                "summary": str(run.RESULTS / rid / "SUMMARY.md"),
            }
    return out
