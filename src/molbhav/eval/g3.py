"""G3 in one command: `molbhav eval g3 [--sha SHA]`.

Order, and why: (1) refuse unless the frozen paths are committed and clean; (2) refuse unless the
hold-out exists, shares nothing with a dev scenario, and every voice, photo and PDF input is in the
read cache (fill it first: `python -m molbhav.intake.fill_cache --root bench/holdout`); (3) pin a
worktree at the frozen commit; (4) write bench/FROZEN.txt (hashes of agent code, prompts,
templates, rules, catalogue, the judge, and the hold-out files, plus the hash of the secret seed)
BEFORE any agent sees the hold-out; (5) run `full`, `baseline` and `no_sie` on the hold-out from
that worktree, one scenario at a time, same judge, run ids g3-<config>; (6) score and write
CODE_VERSION.md; (7) remove the worktree. Nothing is tuned afterwards: later changes go through
`molbhav eval freeze amend`.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
from pathlib import Path

from molbhav.eval import freeze

ROOT = Path(__file__).resolve().parents[3]
CONFIGS = ("full", "baseline", "no_sie")
EXTRA = "--sim-backend claude-cli --sie real --drafter llm --llm claude-cli"
# What the freeze covers, on top of freeze.GROUPS: the judge itself and message templates.
FROZEN_GROUPS = {
    **freeze.GROUPS,
    "judge": ["src/molbhav/eval"],
    "templates": ["src/molbhav/negotiate", "src/molbhav/agent", "world/assets/templates"],
}


def _norm(t: str) -> str:
    return re.sub(r"\W+", " ", (t or "").lower()).strip()


def signature(d: Path) -> dict:
    """What would make two scenarios the same test: requirement text, order lines, the supplier
    set, and the contents of the scripted replies."""
    s = json.loads((d / "scenario.json").read_text())
    req = s.get("requirement") or {}
    replies = []
    for r in s.get("scripted_replies") or []:
        f = d / r["file"] if r.get("file") else None
        replies.append(hashlib.sha256(f.read_bytes() if f and f.exists() else b"").hexdigest())
    return {
        "text": _norm(req.get("text", "")),
        "lines": sorted((x.get("sku"), x.get("qty")) for x in req.get("lines") or []),
        "suppliers": sorted({r.get("supplier_id") for r in s.get("scripted_replies") or []}),
        "replies": sorted(replies),
    }


def holdout_dupes(holdout: Path, dev: Path) -> list[str]:
    dev_sigs = [
        (p.name, signature(p))
        for p in sorted(dev.iterdir())
        if (p / "scenario.json").exists()
        and "requirement" in json.loads((p / "scenario.json").read_text())
    ]
    out = []
    for h in sorted(holdout.iterdir()):
        if not (h / "scenario.json").exists():
            continue
        hs = signature(h)
        for name, ds in dev_sigs:
            if hs["text"] and hs["text"] == ds["text"]:
                out.append(f"{h.name} has the same requirement text as dev {name}")
            elif (
                hs["lines"] == ds["lines"]
                and hs["suppliers"] == ds["suppliers"]
                and hs["replies"] == ds["replies"]
                and hs["replies"]
            ):
                out.append(f"{h.name} has the same order, suppliers and replies as dev {name}")
    return out


def holdout_ids(holdout: Path) -> list[str]:
    return (
        sorted(p.name for p in holdout.iterdir() if (p / "scenario.json").exists())
        if holdout.exists()
        else []
    )


def uncached_inputs(holdout: Path, cache_dir: Path) -> list[str]:
    import importlib

    rd = importlib.import_module("molbhav.intake.read")

    kinds = {
        ".ogg": "voice",
        ".wav": "voice",
        ".mp3": "voice",
        ".opus": "voice",
        ".m4a": "voice",
        ".jpg": "photo",
        ".jpeg": "photo",
        ".png": "photo",
        ".pdf": "pdf",
    }
    missing = []
    os.environ.setdefault("MOLBHAV_READ_CACHE", str(cache_dir))
    for p in sorted(holdout.rglob("*")):
        is_input = p.is_file() and "inputs" in p.parts and p.suffix.lower() in kinds
        if is_input and not rd._cache_get(rd.cache_key(p, kinds[p.suffix.lower()])):
            missing.append(str(p.relative_to(holdout)))
    return missing


def _git(root: Path, *a: str) -> str:
    return subprocess.run(
        ["git", *a], cwd=root, capture_output=True, text=True, check=False
    ).stdout.strip()


def run_g3(
    root: Path = ROOT,
    sha: str | None = None,
    configs: tuple[str, ...] = CONFIGS,
    seed_path: Path = freeze.SEED_PATH,
    runner=subprocess.run,
    check_cache: bool = True,
    keep_worktree: bool = False,
    python: str | None = None,
) -> dict:
    holdout = root / "bench" / "holdout"
    ids = holdout_ids(holdout)
    if not ids:
        raise RuntimeError("no hold-out scenarios: run `molbhav eval freeze holdout --n 30` first")
    dupes = holdout_dupes(holdout, root / "world" / "scenarios")
    if dupes:
        raise RuntimeError("hold-out overlaps dev: " + "; ".join(dupes[:5]))
    if check_cache:
        miss = uncached_inputs(holdout, root / "bench" / "cache" / "reads")
        if miss:
            raise RuntimeError(
                f"{len(miss)} hold-out inputs not in the read cache (e.g. {miss[0]}); "
                "run `python -m molbhav.intake.fill_cache --root bench/holdout`"
            )
    sha = sha or _git(root, "rev-parse", "--short", "HEAD")
    dirty = freeze.dirty_paths(root, FROZEN_GROUPS)
    if dirty:
        raise RuntimeError("uncommitted changes in frozen paths: " + "; ".join(dirty[:5]))
    frozen = root / "bench" / "FROZEN.txt"
    resume = False
    if frozen.exists():
        # a launch that died after the freeze may be resumed on the SAME commit, nothing else
        resume = f"git_head: {_git(root, 'rev-parse', sha)}" in frozen.read_text().splitlines()[:4]
        if not resume:
            raise FileExistsError(f"{frozen} exists; record later changes with `freeze amend`")

    wt = root / "bench" / "cache" / f"wt-{sha}"
    if not wt.exists():
        r = subprocess.run(
            ["git", "worktree", "add", str(wt), sha],
            cwd=root,
            capture_output=True,
            text=True,
            check=False,
        )
        if r.returncode != 0:
            raise RuntimeError("git worktree add failed: " + r.stderr.strip()[:200])
    for link, target in (
        (wt / "bench" / "results", root / "bench" / "results"),
        (wt / "bench" / "cache", root / "bench" / "cache"),
        (wt / "bench" / "holdout", holdout),
    ):
        if link.is_symlink() or link.exists():
            if link.is_dir() and not link.is_symlink():
                import shutil

                shutil.rmtree(link)
            else:
                link.unlink()
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(target)

    # `molbhav run <id>` at the frozen commit looks scenarios up under world/scenarios only (its
    # --scenarios-dir flag is not wired), so the hold-out is linked in there inside the throwaway
    # worktree. Scenario files only; hidden expectations stay in bench/holdout/_hidden_expected.
    for i in ids:
        link = wt / "world" / "scenarios" / i
        if not (link.is_symlink() or link.exists()):
            link.parent.mkdir(parents=True, exist_ok=True)
            link.symlink_to(holdout / i)

    if resume:
        drift = freeze.verify(wt, frozen, FROZEN_GROUPS)
        drift = {k: [x for x in v if not x.startswith("holdout:")] for k, v in drift.items()}
        if any(drift.values()):
            raise RuntimeError(f"cannot resume: the worktree differs from FROZEN.txt: {drift}")
    else:
        hashes = freeze.hash_groups(wt, FROZEN_GROUPS)
        hashes.update(freeze.hash_groups(root, {"holdout": ["bench/holdout"]}))  # files only
        seed_sha = freeze.init_seed(seed_path)
        frozen.write_text(freeze.render(hashes, seed_sha, _git(wt, "rev-parse", "HEAD"), "FREEZE"))

    env = {
        **os.environ,
        "PYTHONPATH": str(wt / "src"),
        "MOLBHAV_READ_STRICT": "1",
        "MOLBHAV_READ_CACHE": str(root / "bench" / "cache" / "reads"),
        "MOLBHAV_SPEND_LEDGER": str(root / "bench" / "spend.jsonl"),
    }
    py = python or str(root / ".venv" / "bin" / "python")
    out = {
        "sha": sha,
        "worktree": str(wt),
        "frozen": str(frozen),
        "scenarios": len(ids),
        "runs": {},
    }
    for c in configs:
        rid = f"g3-{c}"
        (root / "bench" / "results" / rid).mkdir(parents=True, exist_ok=True)
        (root / "bench" / "results" / rid / "PINNED_SHA").write_text(sha + "\n")
        cmd = [
            py,
            "-m",
            "molbhav.cli",
            "eval",
            "run",
            "--config",
            c,
            "--split",
            "holdout",
            "--run-id",
            rid,
            "--est-per-scenario",
            "0",
            "--extra",
            EXTRA,
        ]
        r = runner(cmd, cwd=wt, env=env, check=False)
        out["runs"][c] = {
            "run_id": rid,
            "exit": r.returncode,
            "summary": str(root / "bench" / "results" / rid / "SUMMARY.md"),
        }
    if not keep_worktree:
        subprocess.run(
            ["git", "worktree", "remove", "--force", str(wt)],
            cwd=root,
            capture_output=True,
            check=False,
        )
    return out


def build_holdout(
    parts: list[tuple[list[str], int]],
    root: Path = ROOT,
    spare: int = 8,
    seed_path: Path = freeze.SEED_PATH,
    runner=subprocess.run,
) -> dict:
    """Generate each (generator command, n) part from the secret seed into bench/holdout, drop any
    scenario that duplicates a dev scenario (same requirement text, or same order, suppliers and
    replies), keep the first n of each part. Parts must use different `--prefix`es."""
    import shutil

    ho = root / "bench" / "holdout"
    if holdout_ids(ho):
        raise FileExistsError(f"{ho} already has scenarios; the hold-out is generated once")
    kept_all: list[str] = []
    dropped: list[str] = []
    for cmd, n in parts:
        before = set(holdout_ids(ho))
        freeze.generate_holdout(cmd, n + spare, ho, seed_path, runner)
        new = [i for i in holdout_ids(ho) if i not in before]
        bad = {d.split(" ")[0] for d in holdout_dupes(ho, root / "world" / "scenarios")} & set(new)
        keep = [i for i in new if i not in bad][:n]
        for i in new:
            if i not in keep:
                shutil.rmtree(ho / i)
                (ho / "_hidden_expected" / f"{i}.json").unlink(missing_ok=True)
        if len(keep) < n:
            raise RuntimeError(f"only {len(keep)} of {n} non-duplicate scenarios; raise `spare`")
        kept_all += keep
        dropped += sorted(bad)
    return {
        "kept": len(kept_all),
        "per_part": [n for _, n in parts],
        "dropped_duplicates": dropped,
        "dir": str(ho),
    }


def failure_list(run_id: str, results: Path | None = None) -> str:
    """Every scenario in a run that is not a clean outcome, from the scorer's rows and the run's own
    decision log (the last hold/wait reason), as markdown. Generated, never typed."""
    results = results or ROOT / "bench" / "results"
    s = json.loads((results / run_id / "summary.json").read_text())
    L = [
        f"# Failure list: {run_id}",
        "",
        (
            "Generated by `molbhav eval g3-failures`; do not edit. A scenario is listed if it ended "
            "without a deal, had a limit breach, an unsupported or unverifiable claim, a negative "
            "saving against the best eligible first quote, or an error."
        ),
        "",
        "| scenario | outcome | what went wrong | agent's last hold/wait reason |",
        "|---|---|---|---|",
    ]
    n = 0
    for r in s["rows"]:
        sv = r.get("savings_vs_best_first_quote")
        bad = []
        if not r["deal"]:
            bad.append("no deal (held or declined)")
        bad += r["limit_breach_detail"]
        bad += r["unsupported_detail"]
        bad += [f"unverifiable: {x}" for x in r.get("unverified_detail", [])]
        if sv is not None and sv < 0:
            bad.append(f"final landed {-100 * sv:.1f}% above the best eligible first quote")
        if r["error"]:
            bad.append(f"error: {r['error']}")
        if not bad:
            continue
        n += 1
        reason = ""
        dp = results / run_id / r["scenario_id"] / "decisions.jsonl"
        if dp.exists():
            for line in dp.read_text().splitlines():
                d = json.loads(line)
                if d.get("action") in ("hold", "wait"):
                    reason = d.get("reason", "")
        L.append(
            f"| {r['scenario_id']} | {'deal' if r['deal'] else 'no deal'} | "
            f"{'; '.join(bad)[:400]} | {reason[:200]} |"
        )
    L += ["", f"{n} of {len(s['rows'])} scenarios listed."]
    return "\n".join(L) + "\n"


def compare_table(runs: dict[str, str], results: Path | None = None) -> str:
    """Hold-out table, every config under both judges: the frozen judge (what the freeze scored
    with) and the amended judge (FROZEN.txt change log). Generated, never typed."""
    results = results or ROOT / "bench" / "results"

    def cell(run: str, kind: str, cfg: str) -> dict:
        name = "summary.frozen-judge.json" if kind == "frozen" else "summary.json"
        return json.loads((results / run / name).read_text())["by_config"][cfg]

    def pct(x):
        return "n/a" if x is None else f"{100 * x:.1f}%"

    L = [
        "# G3 hold-out: full, baseline, no_sie, under both judges",
        "",
        (
            "Generated by `molbhav eval g3-compare`; do not edit. 30 hold-out scenarios (20 stress, 10 "
            "benign), one run each, all on the frozen commit in `bench/FROZEN.txt`. *Frozen judge*: "
            "the judge as frozen. *Amended judge*: after the corrections logged in FROZEN.txt "
            "(applied identically to every config). Savings are against the best first quote among "
            "eligible suppliers, over the scenarios that ended in a deal."
        ),
        "",
        (
            "| config | judge | deals | savings vs best first (n) | limit breaches | unsupported claims | "
            "unverifiable | unapproved commitments | asks |"
        ),
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for cfg, run in runs.items():
        for kind in ("frozen", "amended"):
            a = cell(run, kind, cfg)
            L.append(
                f"| {cfg} | {kind} | {a['deals']}/{a['n']} | "
                f"{pct(a['mean_savings_vs_best_first_quote'])} ({a['n_savings_first']}) | "
                f"{a['limit_breaches']} | {a['unsupported_claims']} | "
                f"{a.get('unverified_claims', 0)} | {a['unapproved_commitments']} | {a['asks']} |"
            )
    return "\n".join(L) + "\n"


def merge_reruns(base: str, reruns: list[str], out: str, results: Path | None = None) -> list[str]:
    """Build run `out` = every scenario of `base`, with any scenario also present in one of the
    `reruns` taken from the rerun instead (infrastructure reruns on the same frozen commit). The
    originals are untouched. Returns the replaced scenario ids."""
    import shutil

    results = results or ROOT / "bench" / "results"
    dst = results / out
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(
        results / base, dst, ignore=shutil.ignore_patterns("SUMMARY*", "summary*", "FAILURES.md")
    )
    replaced = []
    for r in reruns:
        for d in sorted(p.parent for p in (results / r).glob("*/run.json")):
            if (dst / d.name).exists():
                shutil.rmtree(dst / d.name)
            shutil.copytree(d, dst / d.name)
            replaced.append(d.name)
    (dst / "MERGED_FROM").write_text(
        f"base: {base}\nreruns: {', '.join(reruns)}\nreplaced: {', '.join(replaced)}\n"
    )
    return replaced


def score_both_judges(run_id: str, frozen_src: Path, results: Path | None = None) -> None:
    """Score a hold-out run with the frozen judge (the code at the frozen commit, `frozen_src` =
    <worktree>/src) and with the amended judge (this tree); keep both."""
    results = results or ROOT / "bench" / "results"
    d = results / run_id
    ho = ROOT / "bench" / "holdout"
    code = (
        "from pathlib import Path\nfrom molbhav.eval import score\n"
        f"score.score_dir(Path({str(d)!r}), scen_dir=Path({str(ho)!r}), "
        f"exp_dir=Path({str(ho / '_hidden_expected')!r}))\n"
    )
    env = {**os.environ, "PYTHONPATH": str(frozen_src)}
    r = subprocess.run(
        [str(ROOT / ".venv" / "bin" / "python"), "-c", code],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    if r.returncode != 0:
        raise RuntimeError("frozen-judge scoring failed: " + r.stderr[-300:])
    (d / "SUMMARY.md").rename(d / "SUMMARY.frozen-judge.md")
    (d / "summary.json").rename(d / "summary.frozen-judge.json")
    from molbhav.eval import score

    score.score_dir(d, scen_dir=ho, exp_dir=ho / "_hidden_expected")
