"""The holdout2 verdict pipeline after h2-run: infra gate (incl. cascade_error) -> `eval score` recompute -> SUMMARY.md.
Purely mechanical: every number comes from the recompute (transcript, PO, hidden world files), never run.json's own
counters; run.json/recompute disagreements are listed. A run with an infra hit is NOT scored: it is listed for rerun.
    molbhav eval holdout2-final --arms live=h2-final-live all-sie=h2-final-all-sie full=h2-final-full baseline=h2-final-baseline \\
        --reps live=2,all-sie=2,full=1,baseline=1 --out bench/results/holdout2-final [--root bench/results] [--dry]
An arm is `name=<run id prefix>`; its runs are `<prefix>-r1..rN`."""

from __future__ import annotations

import json
import os
import random
import statistics as st
from pathlib import Path

from molbhav.eval import infra, score, stats, strategy_f3

ROOT = Path(__file__).resolve().parents[3]


def gate(root: Path, runs: list[str]) -> dict[str, list[str]]:
    """run id -> list of 'scenario: signatures' for every infra-affected scenario (empty dict = clean)."""
    bad: dict[str, list[str]] = {}
    for r in runs:
        hits = [h for h in infra.scan_run(r, root) if h.signatures or h.intake_failures]
        if hits:
            bad[r] = [f"{h.scenario}: {', '.join(h.signatures) or 'intake_failed'}" for h in hits]
    return bad


def read_versions(root: Path, runs: list[str]) -> dict[str, str]:
    """run id -> the read version its arm ran with (written by h2-run next to PINNED_SHA); 'unrecorded' if missing."""
    return {
        r: (
            (root / r / "READ_VERSION").read_text().strip()
            if (root / r / "READ_VERSION").exists()
            else "unrecorded"
        )
        for r in runs
    }


def sim_fingerprints(root: Path, runs: list[str]) -> dict[str, str]:
    """run id -> the simulator fingerprint recorded by h2-run (world's freeze file name and hash); 'unrecorded' if missing."""
    f = "SIM_FINGERPRINT"
    return {
        r: (root / r / f).read_text().strip() if (root / r / f).exists() else "unrecorded"
        for r in runs
    }


def fill_provenance(cache_dir: Path, sha: str, read_version: str, routes: dict[str, str]) -> Path:
    """Write the fill's provenance next to the cache: sha, read version at fill time, routes, files per kind."""
    kinds: dict[str, int] = {}
    for p in cache_dir.glob("*.json"):
        k = "unknown"
        try:
            k = json.loads(p.read_text()).get("kind") or "unknown"
        except (ValueError, OSError):
            pass
        kinds[k] = kinds.get(k, 0) + 1
    (cache_dir / "READ_VERSION").write_text(read_version + "\n")
    out = cache_dir / "PROVENANCE.md"
    out.write_text(
        "# Read cache provenance (script-generated)\n\n"
        f"- sha: {sha}\n- read version at fill time: {read_version}\n- routes: {json.dumps(routes, sort_keys=True)}\n"
        f"- cached reads by kind: {json.dumps(kinds, sort_keys=True)}\n"
    )
    return out


def route_snapshot(mode: str) -> dict:
    """The routing a read fill in `mode` uses right now: the Serverless client's model map (`sl.route()`), the substitute
    switch, and the mode. Called under the mode's environment right after a fill so PROVENANCE says which models
    produced the cached reads."""
    from molbhav.intake.fill_cache import mode_env
    from molbhav.sie import serverless as sl

    with mode_env(mode):
        return {
            "mode": mode,
            "sie_mode": os.environ.get("MOLBHAV_SIE_MODE", ""),
            "serverless_substitutes": os.environ.get("SIE_SERVERLESS_SUBSTITUTES", ""),
            "route": sl.route() if mode == "live" else {},
        }


def fill_provenance_passes(
    cache_dirs: dict[str, Path], roots: list[Path], sha: str, read_version: str
) -> dict[str, Path]:
    """PROVENANCE.md for the two-directory fill, one in each directory: `cache_dirs` maps a mode (live = Serverless
    routes for the live and all-sie arms, local = the container for full and baseline) to its cache directory. Each file
    says the reads wanted of `roots`, how many have a cache file under that mode's keys, per kind which reader produced
    them, and the route and model ids snapshotted at the time of writing (run right after the fill). READ_VERSION is
    written beside it."""
    from molbhav.eval.h2 import PREREG_SETTINGS, reader_fingerprint
    from molbhav.intake.fill_cache import MODES, mode_env, route_variant, wanted_jobs
    from molbhav.intake.read import cache_key

    outs: dict[str, Path] = {}
    for mode in MODES:
        cache_dir = cache_dirs[mode]
        snap = route_snapshot(mode)
        with mode_env(mode):
            jobs = wanted_jobs(roots)
            have: dict[str, dict[str, int]] = {}
            miss = 0
            for kind, path, hint in jobs:
                f = cache_dir / f"{cache_key(path, kind, route_variant(kind, hint))}.json"
                if not f.exists():
                    miss += 1
                    continue
                by = json.loads(f.read_text()).get("read_by") or "unknown"
                have.setdefault(kind, {})[by] = have.setdefault(kind, {}).get(by, 0) + 1
        arms = "live, all-sie" if mode == "live" else "full, baseline"
        arms_list = [a.strip() for a in arms.split(",")]
        L = [
            f"# Read cache provenance: {mode} pass (script-generated)",
            "",
            f"- directory: {cache_dir}",
            f"- serves the arms: {arms} (cache keys differ per route family; the other family has its own directory)",
            f"- sha: {sha}",
            f"- read version at fill time: {read_version}",
            f"- roots: {', '.join(str(r) for r in roots)}",
            f"- route snapshot: {json.dumps(snap, sort_keys=True, ensure_ascii=False)}",
            f"- resolved settings the arms run with (pre-registered, RUN-PLAN; h2-run refuses a difference): {json.dumps({a: PREREG_SETTINGS[a] for a in arms_list if a in PREREG_SETTINGS}, sort_keys=True)}",
            f"- reader fingerprint (files sha256 + routing env): {json.dumps(reader_fingerprint(Path.cwd()), sort_keys=True)}",
            "",
            f"reads wanted {len(jobs)}, present {len(jobs) - miss}, missing {miss}",
            "",
            "| kind | reader (read_by) : count |",
            "|---|---|",
            *[
                f"| {k} | {', '.join(f'{r}: {n}' for r, n in sorted(v.items()))} |"
                for k, v in sorted(have.items())
            ],
            "",
        ]
        (cache_dir / "READ_VERSION").write_text(read_version + "\n")
        outs[mode] = cache_dir / "PROVENANCE.md"
        outs[mode].write_text("\n".join(L) + "\n")
    return outs


def _arm_rows(root: Path, prefix: str, reps: int) -> list[dict[str, dict]]:
    return [strategy_f3.load(root, prefix, k) for k in range(1, reps + 1)]


def gates_section(
    root: Path, arms: dict[str, str], reps: dict[str, int], runs: list[str]
) -> list[str]:
    """Per-run gates h2-run and `eval score` recorded: reader check, resolved settings against the pre-registered dict,
    and the PO-against-accept check. Anything but ok / equal / 0 mismatches is listed as a failure."""
    import re

    from molbhav.eval.h2 import PREREG_SETTINGS

    arm_of = {f"{p}-r{k}": a for a, p in arms.items() for k in range(1, reps.get(a, 1) + 1)}
    fails, rows = [], []
    for r in runs:
        d = root / r
        rc = (
            (d / "READER_CHECK").read_text().strip()
            if (d / "READER_CHECK").exists()
            else "unrecorded"
        )
        try:
            rs = json.loads((d / "RESOLVED_SETTINGS.json").read_text())
        except (OSError, ValueError):
            rs = "unrecorded"
        pre = PREREG_SETTINGS.get(arm_of.get(r, ""))
        m = re.search(
            r"(\d+) POs with a sent accept checked, (\d+) mismatches",
            (d / "SUMMARY.md").read_text() if (d / "SUMMARY.md").exists() else "",
        )
        chk, mis = (int(m.group(1)), int(m.group(2))) if m else (None, None)
        lk = re.search(
            r"Limit leaks[^:]*: (\d+) counted \((\d+) raw",
            (d / "SUMMARY.md").read_text() if (d / "SUMMARY.md").exists() else "",
        )
        leaks = f"{lk.group(1)} ({lk.group(2)} raw)" if lk else "n/a"
        ok_set = (rs == pre) if pre is not None else rs in ("n/a", "unrecorded")
        if rc != "ok":  # every holdout2 arm reads through a fingerprinted cache directory
            fails.append(f"`{r}`: reader check {rc}")
        if not ok_set:
            fails.append(f"`{r}`: resolved settings {rs} against pre-registered {pre}")
        if mis is None:
            fails.append(f"`{r}`: no po_accept line in its SUMMARY")
        elif mis:
            fails.append(f"`{r}`: {mis} PO/accept mismatches")
        rows.append(
            f"| {r} | {rc} | {json.dumps(rs, sort_keys=True)} | {chk if chk is not None else 'n/a'} | {mis if mis is not None else 'n/a'} | {leaks} |"
        )
    return [
        "## Run gates (h2-run and `eval score`)",
        "",
        "| run | reader check | resolved settings | POs with a sent accept | mismatches | limit leaks counted (raw) |",
        "|---|---|---|---|---|---|",
        *rows,
        "",
        (
            "All gates ok."
            if not fails
            else "GATE FAILURES, rerun before scoring: " + "; ".join(fails)
        ),
        "",
    ]


def run(
    arms: dict[str, str],
    reps: dict[str, int],
    out: Path,
    root: Path = ROOT / "bench" / "results",
    dry: bool = False,
) -> Path:
    from molbhav.eval import envscope

    with envscope.scoped(
        default={"MOLBHAV_WORLD": "wide"}
    ):  # the holdout2 world; scoring needs it too
        return _run(arms, reps, out, root, dry)


def _run(arms: dict[str, str], reps: dict[str, int], out: Path, root: Path, dry: bool) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    all_runs = [f"{p}-r{k}" for a, p in arms.items() for k in range(1, reps.get(a, 1) + 1)]
    bad = gate(root, all_runs)
    rvs = read_versions(root, all_runs)
    fill_vs = {
        d: (root.parent / "cache" / d / "READ_VERSION") for d in ("reads-h2-live", "reads-h2-local")
    }
    seen = {d: f.read_text().strip() for d, f in fill_vs.items() if f.exists()}
    # both directories must carry one version (a missing one is not checked, as before); None = no fill recorded
    fill_version = (
        None
        if not seen
        else (next(iter(seen.values())) if len(set(seen.values())) == 1 else "DIFFERS")
    )
    versions = sorted(set(rvs.values()))
    version_ok = (
        len(versions) == 1
        and versions[0] != "unrecorded"
        and (fill_version is None or fill_version == versions[0])
    )
    fps = sorted(set(sim_fingerprints(root, all_runs).values()))
    fp_ok = len(fps) == 1 and fps[0].endswith(":verified")
    L = [
        "# holdout2 verdict"
        + (" (DRY RUN on existing hold-out 1 runs: not a result)" if dry else ""),
        "",
        (
            "Generated by `molbhav.eval.holdout2_final`; do not edit. Steps: infra gate (audit, transcript, decisions, run.json "
            "signatures incl. `cascade_error`), then the `eval score` recompute, then this table. run.json counters are never used."
        ),
        "",
        (
            f"Read version: arms ran with {', '.join(versions)}; fill recorded {fill_version or 'no fill record'}; "
            f"{'consistent' if version_ok else 'NOT CONSISTENT: rerun, the runs did not read with the filled cache version'}."
        ),
        "",
        (
            f"Simulator fingerprint: {', '.join(fps)}; "
            f"{'all arms match' if fp_ok else 'NOT VERIFIED OR NOT ALL ARMS MATCH: the arms did not all run on one verified simulator version, rerun'}. "
            "Hold-out 1 ran on an earlier simulator version than this set, so compare the two only as separate measurements."
        ),
        "",
        f"Infra scan: {'clean, all ' + str(len(all_runs)) + ' runs' if not bad else str(len(bad)) + ' of ' + str(len(all_runs)) + ' runs have infra hits (listed below)'}.",
        "",
    ]
    if bad:
        L += [
            "## Infra gate: "
            + (
                "hits, scored anyway because this is a dry run"
                if dry
                else "runs NOT scored (rerun them)"
            ),
            *[f"- `{r}`: {'; '.join(v[:5])}" for r, v in bad.items()],
            "",
        ]
    ok_runs = [r for r in all_runs if dry or r not in bad]
    for r in ok_runs:
        score.score_dir(root / r)
    L += gates_section(root, arms, reps, ok_runs)
    from molbhav.eval import reader_cells

    L += reader_cells.section(root, arms, reps, ok_runs)
    arm_data: dict[str, list[dict[str, dict]]] = {}
    for a, p in arms.items():
        rs = [k for k in range(1, reps.get(a, 1) + 1) if f"{p}-r{k}" in ok_runs]
        arm_data[a] = [strategy_f3.load(root, p, k) for k in rs]
    L += [
        "## Per config (recompute)",
        "",
        "| config | runs | scenario-runs | deals (Wilson 95%) | saving (deals only) | floor captured | breaches | unsupported | walks | rounds | msgs | wall s |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for a, rs in arm_data.items():
        rows = [r for run_ in rs for r in run_.values()]
        n = len(rows)
        if not n:
            L.append(f"| {a} | 0 | 0 | not scored | | | | | | | | |")
            continue
        d = sum(bool(r["deal"]) for r in rows)
        lo, hi = stats.wilson(d, n)
        sv = [r["sav"] for r in rows if r["deal"] and r["sav"] is not None]
        fl = [r["floor"] for r in rows if r["deal"] and r["floor"] is not None]
        L.append(
            f"| {a} | {len(rs)} | {n} | {d}/{n} ({100 * lo:.0f}-{100 * hi:.0f}%) | {st.mean(sv):.2f}% (n={len(sv)}) | "
            f"{(f'{st.mean(fl):.1f}% (n={len(fl)})') if fl else 'n/a'} | {sum(r['breach'] for r in rows)} | "
            f"{sum(r['unsup'] for r in rows)} | {sum(r['walks'] for r in rows)} | {st.mean(r['rounds'] for r in rows):.2f} | "
            f"{st.mean(r['msgs'] for r in rows):.2f} | {st.mean(r['wall'] for r in rows):.0f} |"
        )
    names = [a for a, rs in arm_data.items() if rs]
    if len(names) > 1:
        L += ["", "## Paired by scenario and repeat (first arm against each other arm)", ""]
        base = names[0]
        for other in names[1:]:
            ka = min(len(arm_data[base]), len(arm_data[other]))
            ids = sorted(set(arm_data[base][0]) & set(arm_data[other][0]))
            lost = gained = 0
            per = []
            for i in ids:
                a_s, b_s = [], []
                for k in range(ka):
                    x, y = arm_data[base][k].get(i), arm_data[other][k].get(i)
                    if not x or not y:
                        continue
                    lost += bool(x["deal"]) and not y["deal"]
                    gained += bool(y["deal"]) and not x["deal"]
                    if x["deal"] and x["sav"] is not None:
                        a_s.append(x["sav"])
                    if y["deal"] and y["sav"] is not None:
                        b_s.append(y["sav"])
                if a_s and b_s:
                    per.append(st.mean(b_s) - st.mean(a_s))
            rnd = random.Random(11)
            bs = (
                sorted(st.mean(rnd.choices(per, k=len(per))) for _ in range(5000))
                if per
                else [0.0] * 5000
            )
            L.append(
                f"- {other} vs {base}: {base} deal only {lost}, {other} deal only {gained}, exact McNemar p = "
                f"{stats.mcnemar_exact(lost, gained):.3f}; saving difference ({other} - {base}) over {len(per)} scenarios: "
                f"{(f'{st.mean(per):+.2f} points, bootstrap 95% CI {bs[125]:+.2f} to {bs[4874]:+.2f}') if per else 'n/a'}. "
                "Repeats of one scenario are not independent: read p as optimistic."
            )
    mism = [
        (a, k + 1, i)
        for a, rs in arm_data.items()
        for k, run_ in enumerate(rs)
        for i, r in run_.items()
        if r["breach"] != r["rj_breach"] or r["unsup"] != r["rj_unsup"]
    ]
    L += ["", f"run.json against the recompute disagree in {len(mism)} scenario-runs: {mism}."]
    (out / "SUMMARY.md").write_text("\n".join(L) + "\n")
    return out / "SUMMARY.md"
