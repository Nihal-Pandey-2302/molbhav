"""E7 skeleton: clone the repo into a temp dir, run the README's shell blocks from the top, and
report every step that did not work as written.

Only committed files are in a clone, so a README that depends on an uncommitted file fails here,
which is the point. Blocks are the fenced ```bash / ```sh blocks in README.md; each non-empty,
non-comment line is one step. A block preceded by `<!-- cleanclone: skip -->` is not run (for
steps that need the user's keys or Docker images we should not pull in a check). Steps run with
the clone as cwd, `.env` absent, and a per-step timeout. After the first failure later steps are
reported as `not run`, since they usually depend on it.

After the README steps, the five demo scenarios named in `demo/CASES` (one scenario id per
line, written by `ship`) are run in the clone with `molbhav run <id> --config full --approve
auto-deny` and must each leave a `run.json`. The clone has no `.env`, so a demo that needs a key
the README never told the reader to set fails here, which is the point.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

SKIP = "<!-- cleanclone: skip -->"
# Never run these even if the README says so; report them as skipped.
DANGEROUS = re.compile(r"\b(sudo|docker\s+(system|volume|image)\s+prune|rm\s+-rf\s+/|git\s+push)\b")


@dataclass
class Step:
    cmd: str
    status: str = "not run"  # ok | failed | skipped | not run
    exit_code: int | None = None
    seconds: float = 0.0
    tail: str = ""


def extract_steps(readme: str) -> list[Step]:
    steps: list[Step] = []
    lines = readme.splitlines()
    i, skip_next = 0, False
    while i < len(lines):
        if SKIP in lines[i]:
            skip_next = True
        m = re.match(r"^\s*```(bash|sh|shell)\s*$", lines[i])
        if m:
            j = i + 1
            while j < len(lines) and not lines[j].strip().startswith("```"):
                cmd = lines[j].strip().removeprefix("$ ").strip()
                if cmd and not cmd.startswith("#"):
                    s = Step(cmd)
                    if skip_next or DANGEROUS.search(cmd):
                        s.status = "skipped"
                    steps.append(s)
                j += 1
            skip_next = False
            i = j
        elif lines[i].strip() and SKIP not in lines[i]:
            skip_next = False
        i += 1
    return steps


def run(source: Path, timeout_s: int = 900, keep: bool = False) -> tuple[Path, list[Step]]:
    work = Path(tempfile.mkdtemp(prefix="molbhav-cleanclone-"))
    clone = work / "repo"
    subprocess.run(["git", "clone", "-q", str(source), str(clone)], check=True)
    steps = extract_steps((clone / "README.md").read_text())
    failed = False
    for s in steps:
        if s.status == "skipped":
            continue
        if failed:
            continue
        t = time.time()
        try:
            p = subprocess.run(
                s.cmd,
                shell=True,
                cwd=clone,
                capture_output=True,
                text=True,
                timeout=timeout_s,
                check=False,
            )
            s.exit_code, out = p.returncode, p.stdout + p.stderr
        except subprocess.TimeoutExpired:
            s.exit_code, out = 124, f"timeout after {timeout_s}s"
        s.seconds = round(time.time() - t, 1)
        s.tail = out[-600:]
        s.status = "ok" if s.exit_code == 0 else "failed"
        failed = s.status == "failed"
    demo = clone / "demo" / "CASES"
    if demo.exists() and not failed:
        for sid in [
            x.strip() for x in demo.read_text().splitlines() if x.strip() and not x.startswith("#")
        ]:
            cmd = (
                f"uv run molbhav run {sid} --config full --approve auto-deny "
                f"--run-id cleanclone && test -f bench/results/cleanclone/{sid}/run.json"
            )
            s = Step(cmd)
            t = time.time()
            try:
                p = subprocess.run(
                    cmd,
                    shell=True,
                    cwd=clone,
                    capture_output=True,
                    text=True,
                    timeout=timeout_s,
                    check=False,
                )
                s.exit_code, out = p.returncode, p.stdout + p.stderr
            except subprocess.TimeoutExpired:
                s.exit_code, out = 124, f"timeout after {timeout_s}s"
            s.seconds, s.tail = round(time.time() - t, 1), out[-600:]
            s.status = "ok" if s.exit_code == 0 else "failed"
            steps.append(s)
            if s.status == "failed":
                break
    if not keep:
        shutil.rmtree(work, ignore_errors=True)
    return clone, steps


def render(source: Path, steps: list[Step]) -> str:
    bad = [s for s in steps if s.status == "failed"]
    out = [
        "# Clean-clone check",
        "",
        f"Source: `{source}`. Steps from README.md code blocks, run in a fresh clone.",
        (
            f"{sum(s.status == 'ok' for s in steps)} ok, {len(bad)} failed, "
            f"{sum(s.status == 'skipped' for s in steps)} skipped, "
            f"{sum(s.status == 'not run' for s in steps)} not run."
        ),
        "",
        "| # | status | exit | s | command |",
        "|---|---|---|---|---|",
    ]
    for n, s in enumerate(steps, 1):
        out.append(
            f"| {n} | {s.status} | {s.exit_code if s.exit_code is not None else ''} "
            f"| {s.seconds} | `{s.cmd}` |"
        )
    for s in bad:
        out += ["", f"## Failed: `{s.cmd}`", "", "```", s.tail, "```"]
    return "\n".join(out) + "\n"
