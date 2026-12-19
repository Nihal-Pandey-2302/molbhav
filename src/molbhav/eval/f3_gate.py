"""FE22: one report for gate F3 and freeze 2. Runs tests and the README checks, reads the newest result of every other
check, and writes SUMMARY.md with PASS / FAIL / PENDING, the evidence path and the SHA per line. It starts no SIE or LLM
run. PENDING means the evidence does not exist yet because a later step makes it (a fill, the rehearsal, holdout2).

molbhav eval f3-gate --out bench/results/f3-gate-<date> [--skip-tests]"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
RES = ROOT / "bench" / "results"
CAP = 180.0
SERVERLESS_STOP = 15.0
READ_VERSION = "auto-002547865781"
FREEZE2_SHA = "5fdae82"  # freeze 2c, DECISIONS 2026-12-17 19:50 (5fdae828)

Row = tuple[str, str, str, str]  # (check, status, evidence, detail)


def _git(*a: str) -> str:
    r = subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True, check=False)
    return r.stdout.strip()


def sha() -> str:
    return _git("rev-parse", "--short", "HEAD")


def newest(pattern: str) -> Path | None:
    c = sorted(
        (p for p in RES.glob(pattern) if p.is_dir() or p.is_file()),
        key=lambda p: (p.stat().st_mtime, p.name),
    )
    return c[-1] if c else None


def _rel(p: Path | None) -> str:
    return str(p.relative_to(ROOT)) if p else "none"


def _sum(p: Path | None) -> str:
    f = (p / "SUMMARY.md") if p and p.is_dir() else p
    return f.read_text() if f and f.exists() else ""


def _ev_sha(p: Path | None) -> str:
    return (
        (_git("log", "-1", "--format=%h", "--", str(p.relative_to(ROOT))) or "uncommitted")
        if p
        else "n/a"
    )


def _run(cmd: list[str], timeout: int) -> tuple[int, str]:
    try:
        r = subprocess.run(
            cmd, cwd=ROOT, capture_output=True, text=True, timeout=timeout, check=False
        )
        return r.returncode, (r.stdout + r.stderr)
    except subprocess.TimeoutExpired:
        return 124, "timeout"


def _failed(out: str) -> str:
    f = [
        ln.split(" - ")[0].replace("FAILED ", "")
        for ln in out.splitlines()
        if ln.startswith("FAILED ")
    ]
    return ("; failed: " + ", ".join(f[:6])) if f else ""


def check_tests(skip: bool) -> list[Row]:
    if skip:
        return [("pytest tests/ (full)", "PENDING", "skipped (--skip-tests)", "")]
    rc, out = _run(["uv", "run", "pytest", "tests", "-q", "-p", "no:cacheprovider"], 3000)
    last = [ln for ln in out.splitlines() if ln.strip()][-1:] or [""]
    rows = [
        (
            "pytest tests/ (full)",
            "PASS" if rc == 0 else "FAIL",
            "command: uv run pytest tests -q",
            f"exit {rc}; {last[0][:160]}{_failed(out)}",
        )
    ]
    return rows


def check_readme() -> list[Row]:
    rc, out = _run(["uv", "run", "python", "-m", "molbhav.cli", "eval", "readme-check"], 300)
    rows = [
        (
            "readme-check exits 0",
            "PASS" if rc == 0 else "FAIL",
            _rel(RES / "readme-check" / "SUMMARY.md"),
            f"exit {rc}; {out.strip().splitlines()[-1][:160] if out.strip() else ''}",
        )
    ]
    rc2, out2 = _run(["uv", "run", "python", "-m", "molbhav.cli", "ui", "readme", "--check"], 300)
    rows.append(
        (
            "`ui readme --check` exits 0",
            "PASS" if rc2 == 0 else "FAIL",
            "command: molbhav ui readme --check",
            f"exit {rc2}; {out2.strip().splitlines()[-1][:160] if out2.strip() else ''}",
        )
    )
    return rows


def check_fuzz(skip: bool) -> list[Row]:
    if skip:
        return [("fuzz gates (tests/sim)", "PENDING", "skipped (--skip-tests)", "")]
    files = sorted(
        str(p.relative_to(ROOT)) for p in (ROOT / "tests" / "sim").glob("test_money_fuzz*gate.py")
    )
    rc, out = _run(["uv", "run", "pytest", *files, "-q", "-p", "no:cacheprovider"], 900)
    last = [ln for ln in out.splitlines() if ln.strip()][-1:] or [""]
    return [
        (
            "fuzz gates (tests/sim)",
            "PASS" if rc == 0 and files else "FAIL",
            ", ".join(files),
            f"exit {rc}; {last[0][:160]}{_failed(out)}",
        )
    ]


def _num(text: str, pat: str) -> int | None:
    m = re.search(pat, text)
    return int(m.group(1)) if m else None


def check_po() -> list[Row]:
    rows: list[Row] = []
    p = newest("po-accept-scan-*")
    t = _sum(p)
    n = _num(t, r"POs with a mismatch: (\d+)")
    chk = _num(t, r"with an accept sent \(checked\): (\d+)")
    rows.append(
        (
            "po-accept-scan: 0 mismatches",
            "PASS" if n == 0 and chk else "FAIL",
            _rel(p),
            f"{n} mismatches over {chk} checked POs",
        )
    )
    p = newest("po-accept-app-*")
    t = _sum(p)
    mis = _num(t, r"Runs with a mismatch[^:]*: (\d+)")
    uns = _num(t, r"without FA51 stamps[^:]*: (\d+)")
    ch = _num(t, r"\(checked\): (\d+)")
    ok = (
        mis == 0 and uns == 0 and bool(ch)
    )  # uns None = a report from before the stamp check: not a pass
    rows.append(
        (
            "po-accept-app: 0 mismatches, 0 unstamped",
            "PASS" if ok else ("DEFERRED" if mis == 0 and not ch else "FAIL"),
            _rel(p),
            f"{ch} checked runs, {mis} mismatching, {uns} unstamped"
            + ("; deferred to the final run (coord 2026-12-19), nearest evidence: basket smoke 12-17 102821-4da0, 0 problems" if mis == 0 and not ch else " (re-run on the FA52+ rehearsal is the acceptance run)"),
        )
    )
    return rows


def check_guard() -> list[Row]:
    p = newest("public-guard-probe-*")
    t = _sum(p)
    leaks = _num(t, r"leaks: (\d+)")
    return [
        ("public guard probe: 0 leaks", "PASS" if leaks == 0 else "FAIL", _rel(p), f"leaks {leaks}")
    ]


def check_h2() -> list[Row]:
    from molbhav.eval import h2

    rows: list[Row] = []
    plan = (ROOT / "bench" / "holdout2" / "RUN-PLAN.md").read_text()
    ok_plan = all(
        f"{{cascade: true, combined_read: false, guard_skip: false, engine: {e}}}" in plan
        for e in ("real", "all-sie")
    )
    rows.append(
        (
            "h2 pre-registered settings (code = RUN-PLAN)",
            "PASS" if ok_plan and h2.PREREG_SETTINGS else "FAIL",
            "src/molbhav/eval/h2.py PREREG_SETTINGS; bench/holdout2/RUN-PLAN.md",
            f"live {h2.PREREG_SETTINGS['live']}",
        )
    )
    for d in ("reads-h2-live", "reads-h2-local"):
        f = ROOT / "bench" / "cache" / d / "READER_FINGERPRINT.json"
        rows.append(
            (
                f"h2 reader fingerprint recorded: {d}",
                "PASS" if f.exists() else "PENDING",
                _rel(f) if f.exists() else f"bench/cache/{d}/ (the post-freeze fill writes it)",
                "" if f.exists() else "no fingerprint until the fill",
            )
        )
    allsims = sorted((ROOT / "world" / "results").glob("sim-fingerprint-*.txt"))
    sims = [f for f in allsims if f.name.startswith(f"sim-fingerprint-{FREEZE2_SHA}")]
    rows.append(
        (
            "simulator fingerprint file (world)",
            "PASS" if sims else "PENDING",
            _rel(sims[-1]) if sims else f"world/results/sim-fingerprint-{FREEZE2_SHA}*.txt",
            ""
            if sims
            else "written by world at freeze 2"
            + (f" (found only other SHAs: {', '.join(f.name for f in allsims)})" if allsims else ""),
        )
    )
    rows.append(
        (
            "h2 retired scenarios excluded; n",
            "PASS" if h2.RETIRED and len(h2.RETIRED) == 2 else "FAIL",
            "src/molbhav/eval/h2.py RETIRED",
            f"{len(h2.RETIRED)} retired",
        )
    )
    return rows


def check_read_version() -> list[Row]:
    from molbhav.intake.read import read_version

    v = read_version()
    return [
        (
            "read_version = " + READ_VERSION,
            "PASS" if v == READ_VERSION else "FAIL",
            "src/molbhav/intake/read.py read_version()",
            f"got {v}",
        )
    ]


def spend_breakdown() -> dict:
    """Three separate figures from the ledgers the cap check counts: Anthropic API dollars (stream llm, rows that carry a
    price), claude -p tokens (model claude-cli, priced $0 in the ledger) and SIE Serverless dollars (stream sie).
    `bench` is `bench/spend.jsonl` alone; `all` adds the live-session ledgers (what `spend.check` counts)."""
    from molbhav.eval import spend

    def tally(rows: list[dict]) -> dict:
        api: dict[str, float] = {}
        cli = 0
        sie = 0.0
        for e in rows:
            if e["stream"] == "sie":
                sie += e["usd"]
            elif e.get("model") == "claude-cli":
                cli += sum(
                    e.get(k, 0) or 0
                    for k in ("tokens_in", "tokens_out", "cache_read", "cache_write")
                )
            else:
                api[e["model"]] = api.get(e["model"], 0.0) + e["usd"]
        return {
            "api_usd": round(sum(api.values()), 4),
            "api_by_model": {k: round(v, 4) for k, v in sorted(api.items()) if v},
            "cli_tokens": cli,
            "serverless_usd": round(sie, 4),
        }

    return {
        "bench": tally(spend.entries(ROOT / "bench" / "spend.jsonl")),
        "all": tally(spend.entries()),
    }


def check_spend() -> list[Row]:
    b = spend_breakdown()
    a, k = b["all"], b["bench"]
    ev = "bench/spend.jsonl plus the live-session ledgers (molbhav eval spend)"
    return [
        (
            "Anthropic API spend under the $180 cap (stream llm, priced rows)",
            "PASS" if a["api_usd"] < CAP else "FAIL",
            ev,
            f"${a['api_usd']} of ${CAP} (bench ledger alone ${k['api_usd']}; {a['api_by_model']})",
        ),
        (
            "claude -p tokens (priced $0 in the ledger; not API spend)",
            "PASS",
            ev,
            f"{a['cli_tokens']:,} tokens (bench ledger alone {k['cli_tokens']:,})",
        ),
        (
            "SIE Serverless spend under the $15 stop",
            "PASS" if a["serverless_usd"] < SERVERLESS_STOP else "FAIL",
            ev,
            f"${a['serverless_usd']} of ${SERVERLESS_STOP} (bench ledger alone ${k['serverless_usd']})",
        ),
    ]


def check_decisions() -> list[Row]:
    rows: list[Row] = []
    p = newest("cascade-eval-final-*")
    rows.append(
        (
            "F3 input: cascade (final-config rerun)",
            "PASS" if p else "PENDING",
            _rel(p),
            "decided 2026-12-13 23:25 (team decision); final rerun present" if p else "no rerun",
        )
    )
    p = newest("inbound-screen-f3-media")
    rows.append(
        (
            "F3 input: inbound screen stays off (switch-on rule not met)",
            "PASS" if p else "PENDING",
            _rel(p),
            "decided 2026-12-13 19:30; no re-measure needed unless the rule is met",
        )
    )
    p = newest("holdout2-final")
    h = _sum(p)
    rows.append(
        (
            "F3 input: engine choice, holdout numbers (deals, limits, claims) from holdout2-final",
            "PASS" if h and "GATE FAILURES" not in h and "DRY RUN" not in h else "PENDING",
            _rel(p),
            "needs the post-freeze holdout2 arms; DRY and gate-failing summaries do not count",
        )
    )
    fw = sorted((ROOT / "world" / "results").glob("fw30-*/SUMMARY.md"))
    has = bool(fw) and "p95" in fw[-1].read_text().lower()
    rows.append(
        (
            "F3 input: engine choice, turn p95 with 3 concurrent replies, default vs all-sie (measured, comparison stated)",
            "PASS" if has else "PENDING",
            _rel(fw[-1]) if fw else "world/results/fw30-*/ (world's slot 10)",
            "a measurement with the engine comparison stated, not a fixed threshold (team decision of 2026-12-14 19:55)",
        )
    )
    rows.append(
        (
            "F3 input: memory_search",
            "PASS",
            "team decision of 2026-12-14 19:55",
            "off by decision; no measurement run",
        )
    )
    p = newest("band-precision-*")
    judged = newest("band-precision-holdout2*") is not None
    p = newest("band-precision-holdout2*") or p
    not_measurable = False
    try:
        arms = json.loads((p / "results.json").read_text()).get("arms") or {}
        not_measurable = bool(arms) and not any(a.get("price_band_on") or a.get("rows_naming_price_band") for a in arms.values())
    except (OSError, ValueError, AttributeError):
        pass
    rows.append(
        (
            "F3 input: band asks warranted (judged holdout2 asks)",
            "NOT RUN" if (judged and not_measurable) else ("PASS" if judged else "PENDING"),
            _rel(p),
            "price_band was off in every holdout2 arm, so n = 0: not measurable on these arms, not a precision of 0 (coord 2026-12-19); "
            "the dev measure is bench/results/band-precision-2026-12-14"
            if (judged and not_measurable)
            else ("sie's scorer exists; true precision needs judged holdout2 asks" if not judged else ""),
        )
    )
    return rows


def run(out: Path, skip_tests: bool = False) -> tuple[Path, int]:
    head = sha()
    rows: list[Row] = []
    for fn in (
        lambda: check_tests(skip_tests),
        check_readme,
        lambda: check_fuzz(skip_tests),
        check_po,
        check_guard,
        check_h2,
        check_read_version,
        check_spend,
        check_decisions,
    ):
        try:
            rows += fn()
        except Exception as e:  # noqa: BLE001
            rows.append(
                (getattr(fn, "__name__", "check"), "FAIL", "-", f"{type(e).__name__}: {e}"[:200])
            )
    out.mkdir(parents=True, exist_ok=True)
    fails = [r for r in rows if r[1] == "FAIL"]
    pend = [r for r in rows if r[1] == "PENDING"]
    dfr = [r for r in rows if r[1] in ("DEFERRED", "NOT RUN")]
    L = [
        "# F3 gate and freeze 2: one report",
        "",
        f"Generated by `molbhav eval f3-gate` at SHA {head}; do not edit. It runs tests and the README checks and reads the newest result of every other check; it starts no SIE or LLM run. PENDING = the evidence is made by a later step (fill, rehearsal, holdout2), not yet red.",
        "",
        f"**{len(rows) - len(fails) - len(pend) - len(dfr)} PASS, {len(fails)} FAIL, {len(pend)} PENDING, {len(dfr)} DEFERRED or NOT RUN.**",
        "",
        "| check | status | evidence | evidence commit | detail |",
        "|---|---|---|---|---|",
    ]
    for c, s, ev, d in rows:
        p = ROOT / ev.split(";")[0].split(",")[0].strip()
        L.append(
            f"| {c} | {s} | {ev} | {_ev_sha(p) if p.exists() else head} | {d.replace('|', '/')} |"
        )
    if fails:
        L += ["", "## Red list", *[f"- {c}: {d} ({ev})" for c, _, ev, d in fails]]
    (out / "SUMMARY.md").write_text("\n".join(L) + "\n")
    return out / "SUMMARY.md", 1 if fails else 0


if __name__ == "__main__":
    print(run(Path(sys.argv[1]))[0])
