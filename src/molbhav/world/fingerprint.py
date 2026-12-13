"""Simulator fingerprint for the hold-out 2 freeze (FW35).

    uv run python -m molbhav.world.fingerprint                 # print sha256sum-format lines for the frozen files
    uv run python -m molbhav.world.fingerprint --write         # write world/results/sim-fingerprint-<head sha>.txt
    uv run python -m molbhav.world.fingerprint --check FILE    # exit 1 if any file differs from FILE

Run it from the tree you want to fingerprint (a pinned worktree works): it hashes the files git tracks there.
Output is sha256sum format (`<64 hex>  <repo-relative path>`), sorted by path, files only, then one comment line
`# combined <sha256 of the sorted lines>`, which `sha256sum -c` ignores.
"""

from __future__ import annotations

import argparse
import hashlib
import subprocess
import sys
from pathlib import Path

FROZEN = [
    "src/molbhav/sim",
    "world/sim",
    "src/molbhav/world/runtime.py",
    "src/molbhav/world/cast.py",
    "world/wide",
    "world/buyer.json",
    "world/catalogue.json",
    "world/suppliers.json",
    "world/history.json",
    "world/prices_reference.json",
]


def _root() -> Path:
    return Path(subprocess.check_output(["git", "rev-parse", "--show-toplevel"], text=True).strip())


def lines(root: Path | None = None) -> list[str]:
    root = root or _root()
    files = subprocess.check_output(["git", "ls-files", "-z", "--", *FROZEN], cwd=root).decode().split("\0")
    files = sorted(f for f in files if f and "__pycache__" not in f and not f.endswith((".pyc", ".md")))
    return [f"{hashlib.sha256((root / f).read_bytes()).hexdigest()}  {f}" for f in files]


def render(root: Path | None = None) -> str:
    ls = lines(root)
    combined = hashlib.sha256("\n".join(ls).encode()).hexdigest()
    return "\n".join(ls) + f"\n# combined {combined}\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--check", metavar="FILE")
    a = ap.parse_args()
    root = _root()
    text = render(root)
    if a.check:
        want = {ln.split("  ", 1)[1]: ln.split("  ", 1)[0] for ln in Path(a.check).read_text().splitlines()
                if ln and not ln.startswith("#")}
        have = {ln.split("  ", 1)[1]: ln.split("  ", 1)[0] for ln in text.splitlines() if ln and not ln.startswith("#")}
        bad = sorted(k for k in want.keys() | have.keys() if want.get(k) != have.get(k))
        for k in bad:
            print("DIFF", k)
        print("ok" if not bad else f"{len(bad)} file(s) differ")
        return 1 if bad else 0
    if a.write:
        sha = subprocess.check_output(["git", "rev-parse", "--short=7", "HEAD"], cwd=root, text=True).strip()
        p = root / f"world/results/sim-fingerprint-{sha}.txt"
        p.write_text(text)
        print(p)
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
