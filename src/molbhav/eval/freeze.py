"""E6: freeze hashes and the hold-out procedure.

`freeze` records a SHA-256 of every file in the frozen groups (agent code, prompts, rules,
catalogue and configs) and of the hold-out seed into bench/FROZEN.txt. `verify` recomputes and
lists what changed. `amend` appends a new dated section with the new hashes and a reason; the
original section is never rewritten, so the history shows exactly what moved after the freeze.

The seed lives outside the repo (default ~/.molbhav-holdout-seed, mode 600). Only its SHA-256 is
written down; the seed itself is never printed or passed on a command line. It reaches the world
generator through the environment variable MOLBHAV_HOLDOUT_SEED, so it doesn't appear in `ps`.
"""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import stat
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SEED_PATH = Path(os.environ.get("MOLBHAV_HOLDOUT_SEED_FILE", Path.home() / ".molbhav-holdout-seed"))
FROZEN = ROOT / "bench" / "FROZEN.txt"
HOLDOUT = ROOT / "bench" / "holdout"
IGNORE_PARTS = {"__pycache__", ".pytest_cache", ".ruff_cache"}
GROUPS: dict[str, list[str]] = {
    "agent_code": [
        "src/molbhav/agent",
        "src/molbhav/negotiate",
        "src/molbhav/policy",
        "src/molbhav/ledger",
        "src/molbhav/store",
        "src/molbhav/intake",
        "src/molbhav/match",
        "src/molbhav/sie",
    ],
    "prompts": ["bench/prompts"],
    "rules": ["src/molbhav/negotiate/rules.py", "src/molbhav/policy"],
    "catalogue": [
        "world/catalogue.json",
        "world/buyer.json",
        "world/suppliers.json",
        "world/history.json",
    ],
    "configs": ["src/molbhav/contracts.py", "pyproject.toml", "uv.lock"],
}


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def files_in(spec: str, root: Path) -> list[Path]:
    p = root / spec
    if p.is_file():
        return [p]
    if p.is_dir():
        return sorted(
            f
            for f in p.rglob("*")
            if f.is_file()
            and not (set(f.relative_to(root).parts) & IGNORE_PARTS)
            and f.suffix != ".pyc"
        )
    return []


def hash_groups(root: Path = ROOT, groups: dict[str, list[str]] | None = None) -> dict:
    """{group: {"files": {relpath: sha}, "tree": sha}}, files de-duplicated within a group."""
    out = {}
    for g, specs in (groups or GROUPS).items():
        files: dict[str, str] = {}
        for spec in specs:
            for f in files_in(spec, root):
                files[str(f.relative_to(root))] = sha256_file(f)
        tree = hashlib.sha256("".join(f"{k} {v}\n" for k, v in sorted(files.items())).encode())
        out[g] = {"files": dict(sorted(files.items())), "tree": tree.hexdigest()}
    return out


def init_seed(path: Path = SEED_PATH) -> str:
    """Create the seed if absent (never overwrite). Returns its SHA-256, not the seed."""
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as fh:
            fh.write(str(secrets.randbelow(2**62)))
    if stat.S_IMODE(path.stat().st_mode) & 0o077:
        raise PermissionError(f"{path} must be mode 600")
    return hashlib.sha256(path.read_text().strip().encode()).hexdigest()


def _git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=root, capture_output=True, text=True, check=False
    ).stdout.strip()


def dirty_paths(root: Path, groups: dict[str, list[str]]) -> list[str]:
    specs = sorted({s for v in groups.values() for s in v})
    return [ln for ln in _git(root, "status", "--porcelain", "--", *specs).splitlines() if ln]


def render(h: dict, seed_sha: str, commit: str, title: str, reason: str = "") -> str:
    L = [
        f"== {title} ==",
        f"time: {time.strftime('%Y-%m-%d %H:%M:%S %z')}",
        f"git_head: {commit}",
        f"holdout_seed_sha256: {seed_sha}",
    ]
    if reason:
        L.append(f"reason: {reason}")
    for g, d in h.items():
        L += ["", f"[{g}] tree {d['tree']} ({len(d['files'])} files)"]
        L += [f"  {v}  {k}" for k, v in d["files"].items()]
    return "\n".join(L) + "\n"


def parse_latest(text: str) -> tuple[dict[str, dict[str, str]], str]:
    """Hashes in the most recent section of FROZEN.txt, as {group: {path: sha}}, and the seed hash."""
    sec = text.split("== ")[-1]
    groups: dict[str, dict[str, str]] = {}
    seed, cur = "", None
    for ln in sec.splitlines():
        if ln.startswith("holdout_seed_sha256: "):
            seed = ln.split(": ", 1)[1]
        elif ln.startswith("["):
            cur = ln[1 : ln.index("]")]
            groups[cur] = {}
        elif ln.startswith("  ") and cur:
            sha, path = ln.strip().split("  ", 1)
            groups[cur][path] = sha
    return groups, seed


def freeze(
    root: Path = ROOT,
    frozen: Path = FROZEN,
    seed_path: Path = SEED_PATH,
    groups: dict[str, list[str]] | None = None,
    allow_dirty: bool = False,
) -> Path:
    if frozen.exists():
        raise FileExistsError(f"{frozen} exists; use `amend` to record a post-freeze change")
    g = groups or GROUPS
    dirty = dirty_paths(root, g)
    if dirty and not allow_dirty:
        raise RuntimeError("uncommitted changes in frozen paths: " + "; ".join(dirty[:5]))
    frozen.parent.mkdir(parents=True, exist_ok=True)
    frozen.write_text(
        render(
            hash_groups(root, g), init_seed(seed_path), _git(root, "rev-parse", "HEAD"), "FREEZE"
        )
    )
    return frozen


def verify(
    root: Path = ROOT, frozen: Path = FROZEN, groups: dict[str, list[str]] | None = None
) -> dict:
    """Compare the working tree to the latest section. Returns {added, removed, changed}."""
    want, _ = parse_latest(frozen.read_text())
    have = {g: d["files"] for g, d in hash_groups(root, groups or GROUPS).items()}
    diff = {"added": [], "removed": [], "changed": []}
    for g in set(want) | set(have):
        w, h = want.get(g, {}), have.get(g, {})
        diff["added"] += [f"{g}:{k}" for k in h.keys() - w.keys()]
        diff["removed"] += [f"{g}:{k}" for k in w.keys() - h.keys()]
        diff["changed"] += [f"{g}:{k}" for k in h.keys() & w.keys() if h[k] != w[k]]
    return {k: sorted(v) for k, v in diff.items()}


def amend(
    reason: str,
    root: Path = ROOT,
    frozen: Path = FROZEN,
    seed_path: Path = SEED_PATH,
    groups: dict[str, list[str]] | None = None,
) -> dict:
    """Append a post-freeze section (hashes as they are now, with what changed and why)."""
    if not reason.strip():
        raise ValueError("a reason is required")
    d = verify(root, frozen, groups)
    if not any(d.values()):
        raise RuntimeError("nothing changed since the last section")
    with frozen.open("a") as fh:
        fh.write(
            "\n"
            + render(
                hash_groups(root, groups or GROUPS),
                init_seed(seed_path),
                _git(root, "rev-parse", "HEAD"),
                "POST-FREEZE CHANGE",
                reason,
            )
        )
        fh.write("changed: " + json.dumps(d) + "\n")
    return d


def generate_holdout(
    cmd: list[str], n: int, out: Path = HOLDOUT, seed_path: Path = SEED_PATH, runner=subprocess.run
) -> Path:
    """Run world's generator with the seed in the environment. `cmd` is the generator command
    (default `molbhav world generate`); it receives `--n N --out DIR` and must read the seed from
    MOLBHAV_HOLDOUT_SEED. The seed never appears in argv, logs or this process's output."""
    init_seed(seed_path)
    raw = seed_path.read_text().strip()
    seed_int = raw if raw.isdigit() else str(int(raw, 16))  # world's generator wants an integer
    env = {**os.environ, "MOLBHAV_HOLDOUT_SEED": seed_int}
    out.mkdir(parents=True, exist_ok=True)
    r = runner([*cmd, "--n", str(n), "--out", str(out)], env=env, check=False)
    if r.returncode != 0:
        raise RuntimeError(f"hold-out generator exited {r.returncode}")
    if not any(p.is_dir() and (p / "scenario.json").exists() for p in out.iterdir()):
        raise RuntimeError("generator produced no scenario folders")
    return out
