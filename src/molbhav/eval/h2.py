"""FE2 runner: the second hold-out (bench/holdout2, wide world) through a pinned git worktree.

`molbhav run` looks scenarios up under world/scenarios only, so (as g3 did) the hold-out scenarios are linked
into a throwaway worktree of the pinned commit; results, caches and the hold-out itself are symlinks to the
main tree. One call runs one config for `repeats` repetitions (run ids `h2-<config>-r<k>`), resumable: a
scenario with a run.json is not run again. Everything is scored by `eval run` (the common judge, wide world).

    molbhav eval h2-run --configs live all-sie --only <ids|first N> --repeats 1 [--sha <commit>] [--tag pilot]
"""

from __future__ import annotations

import hashlib
import json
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


READER_FILES = (  # not covered by read_version(): they change what a read returns without re-keying the cache
    "src/molbhav/intake/voice_prep.py",
    "src/molbhav/sie/serverless.py",
    "src/molbhav/intake/read.py",
    "src/molbhav/intake/lang.py",
    "src/molbhav/intake/cascade.py",  # cascade / guard settings (guard_skip) live here
    "src/molbhav/intake/turn_combined.py",  # the combined read
    "src/molbhav/agent/live/settings.py",  # defaults of combined_read / guard_skip (per-request session settings)
    "src/molbhav/agent/live/plan.py",  # reads cascade / combined_read / guard_skip from the request
    "src/molbhav/negotiate/cli.py",  # resolve_named: what live / all-sie arms run with
)
READER_ENV = (  # every env var that changes routing or the cascade; unset is recorded as ""
    "SIE_SERVERLESS_SUBSTITUTES",
    "MOLBHAV_READ_LEGACY",
    "MOLBHAV_HEDGE_S",
    "MOLBHAV_CASCADE",
    "MOLBHAV_CASCADE_ALWAYS",
    "MOLBHAV_GUARD_MODEL",
    "MOLBHAV_READ_STRICT",
    "MOLBHAV_SERVERLESS_DEADLINE_S",
    "SIE_SERVERLESS",
    "SIE_BASE_URL_SERVERLESS",
)
READER_FREEZE = {
    "read_version": "auto-002547865781",
    "read_py_commit": "293b87d",
}  # sie, reader-freeze-check-2026-12-14


# Pre-registered in bench/holdout2/RUN-PLAN.md ("Resolved settings"): what each live-family arm runs with.
PREREG_SETTINGS = {
    "live": {"cascade": True, "combined_read": False, "guard_skip": False, "engine": "real"},
    "all-sie": {"cascade": True, "combined_read": False, "guard_skip": False, "engine": "all-sie"},
}


def resolved_settings(config: str, extra: str = "") -> dict | None:
    """The {cascade, combined_read, guard_skip, engine} an arm will run with: `negotiate.cli.resolve_named` applied to
    the arm's own flags (EXTRA plus `extra`); combined_read / guard_skip are off unless a --setting turns them on.
    None for configs that are not live-family."""
    import shlex
    from types import SimpleNamespace

    if config not in PREREG_SETTINGS:
        return None
    from molbhav.negotiate.cli import resolve_named

    toks = shlex.split(f"{EXTRA.get(config, '')} {extra}")
    sets = [
        t.split("=", 1)[1] if t.startswith("--setting=") else toks[i + 1]
        for i, t in enumerate(toks)
        if t.startswith("--setting") and (t.startswith("--setting=") or i + 1 < len(toks))
    ]
    args = SimpleNamespace(config=config, no_cascade="--no-cascade" in toks, setting=sets, llm=None)
    env = dict(os.environ)
    try:
        st = resolve_named(args)["settings"]  # type: ignore[index]
    finally:
        os.environ.clear()
        os.environ.update(env)  # resolve_named setdefaults the live env; leave ours untouched
    return {
        "cascade": bool(st.get("cascade")),
        "combined_read": bool(st.get("combined_read", False)),
        "guard_skip": bool(st.get("guard_skip", False)),
        "engine": st.get("engine"),
    }


def reader_fingerprint(tree: Path) -> dict:
    """sha256 of the reader files `read_version()` does not cover, plus the env that changes routing, for `tree`."""
    return {
        "files": {
            f: hashlib.sha256((tree / f).read_bytes()).hexdigest()
            if (tree / f).is_file()
            else "missing"
            for f in READER_FILES
        },
        "env": {k: os.environ.get(k, "") for k in READER_ENV},
    }


def verify_reader(wt: Path, cache_dir: str) -> str:
    """Compare the pinned tree's reader files and env with the fingerprint recorded in `cache_dir` at the fill
    (READER_FINGERPRINT.json, written by holdout2-fillcheck). 'ok' or why not."""
    f = Path(cache_dir) / "READER_FINGERPRINT.json"
    if not f.is_file():
        return f"no READER_FINGERPRINT.json in {cache_dir}"
    want, got = json.loads(f.read_text()), reader_fingerprint(wt)
    bad = [k for k in READER_FILES if want.get("files", {}).get(k) != got["files"][k]]
    bad += [f"env {k}" for k in READER_ENV if want.get("env", {}).get(k) != got["env"][k]]
    return "ok" if not bad else "MISMATCH: " + ", ".join(bad)


# Pre-registered in RUN-PLAN: scenarios that ran before the freeze on pre-freeze code and sat in a shared path
# (the 2026-12-14 offline dry run). Never run or scored; the headline n excludes them.
RETIRED = ("hy6282cbfa-000", "hy6282cbfa-001")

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


def verify_fingerprint(wt: Path, sha: str | None = None) -> str:
    """Recompute sha256 of every path world's `world/results/sim-fingerprint-<sha>.txt` lists (lines `<sha256>  <path>`),
    from the pinned tree, and compare. Returns `<file>:<hash12>:verified`, `unrecorded` (no file) or `MISMATCH ...`."""
    files = sorted((wt / "world" / "results").glob("sim-fingerprint-*.txt"))
    if sha:
        # world writes the file in a commit AFTER the frozen one (it records that commit's hashes), so the pinned tree
        # cannot hold it: read the file named for the pinned SHA from the main tree and hash the pinned tree's paths.
        files = sorted((ROOT / "world" / "results").glob(f"sim-fingerprint-{sha[:7]}*.txt")) or files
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
    settings: dict = {}
    if split == "holdout2":
        for c in configs:
            r = resolved_settings(c, extra)
            if r is not None:
                settings[c] = r
        bad_s = {
            c: {"got": v, "pre_registered": PREREG_SETTINGS[c]}
            for c, v in settings.items()
            if v != PREREG_SETTINGS[c]
        }
        if bad_s and not os.environ.get("MOLBHAV_ALLOW_NO_FINGERPRINT"):
            raise SystemExit(
                f"refusing to run: resolved settings differ from the pre-registered ones in RUN-PLAN: {bad_s} "
                "(MOLBHAV_ALLOW_NO_FINGERPRINT=1 for a pilot; its runs are not scored)"
            )
    ids = g3.holdout_ids(ROOT / "bench" / split)
    if split == "holdout2":
        ids = [i for i in ids if i not in RETIRED]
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
    sim_fp = verify_fingerprint(wt, sha)
    if (
        split == "holdout2"
        and not sim_fp.endswith(":verified")
        and not os.environ.get("MOLBHAV_ALLOW_NO_FINGERPRINT")
    ):
        raise SystemExit(
            f"refusing to run: simulator fingerprint {sim_fp}. A hold-out 2 arm needs world's file for the pinned tree "
            "(set MOLBHAV_ALLOW_NO_FINGERPRINT=1 for a pilot or dry run; its runs are then not scored)"
        )
    reader = {}
    if split == "holdout2":
        for c in configs:
            reader[c] = verify_reader(wt, read_cache_for(c, split))
        bad = {c: v for c, v in reader.items() if v != "ok"}
        if bad and not os.environ.get("MOLBHAV_ALLOW_NO_FINGERPRINT"):
            raise SystemExit(
                f"refusing to run: the pinned tree's reader differs from the one the read cache was filled with: {bad}. "
                "Refill, or rerun the fill check at this SHA (MOLBHAV_ALLOW_NO_FINGERPRINT=1 for a pilot; its runs are not scored)"
            )
    out = {
        "resolved_settings": settings,
        "reader_check": reader,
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
            (run.RESULTS / rid / "READER_CHECK").write_text(reader.get(c, "n/a") + "\n")
            (run.RESULTS / rid / "RESOLVED_SETTINGS.json").write_text(
                json.dumps(settings.get(c, "n/a"), sort_keys=True) + "\n"
            )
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
