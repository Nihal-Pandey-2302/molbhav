#!/usr/bin/env python3
"""Scan the working tree and full git history for secrets. Never prints a secret value.

Usage: uv run python docs/publish/scan_secrets.py [--repo .]
Exit 0 = nothing found, 1 = findings, 2 = scan error.
Checks: (a) key-shaped strings, (b) exact values from the local .env (if present) anywhere,
(c) .env tracked or in history, (d) private-key blocks. Findings show file, line, pattern, redacted hint.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

PATTERNS = {
    "anthropic-key": r"sk-ant-[A-Za-z0-9_\-]{20,}",
    "openai-style-key": r"sk-[A-Za-z0-9]{32,}",
    "github-token": r"gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,}",
    "aws-access-key": r"AKIA[0-9A-Z]{16}",
    "google-api-key": r"AIza[0-9A-Za-z_\-]{35}",
    "slack-token": r"xox[abprs]-[A-Za-z0-9\-]{10,}",
    "private-key-block": r"-----BEGIN (?:RSA |EC |OPENSSH |DSA |PGP )?PRIVATE KEY",
    "bearer-token": r"(?i)authorization\s*[:=]\s*['\"]?bearer\s+[A-Za-z0-9._\-]{20,}",
    "assigned-secret": r"(?i)\b(?:api[_-]?key|secret|token|password)\b\s*[:=]\s*['\"][A-Za-z0-9/+_\-]{20,}['\"]",
}
COMPILED = {k: re.compile(v) for k, v in PATTERNS.items()}
# Possible real phone numbers (project rule: no messages to real numbers, none in the repo). Warnings only,
# since fixtures may hold obviously fake ones; review each by hand.
PHONE = re.compile(r"(?<![\d.])(?:\+91[\s-]?)?[6-9]\d{9}(?!\d)")
ENV_KEYS_IGNORE = {"SIE_BASE_URL"}  # not secrets
MIN_ENV_LEN = 8


def git(repo: Path, *args: str) -> str:
    p = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, errors="replace", check=False)
    if p.returncode != 0:
        raise RuntimeError(p.stderr.strip())
    return p.stdout


def env_secrets(repo: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    f = repo / ".env"
    if f.exists():
        for line in f.read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                v = v.strip().strip("'\"")
                if len(v) >= MIN_ENV_LEN and k.strip() not in ENV_KEYS_IGNORE:
                    out[k.strip()] = v
    return out


def scan_text(label: str, text: str, secrets: dict[str, str], warn: list[str] | None = None) -> list[str]:
    hits = []
    for n, line in enumerate(text.splitlines(), 1):
        for name, rx in COMPILED.items():
            if rx.search(line):
                hits.append(f"{label}:{n}: {name}")
        for k, v in secrets.items():
            if v in line:
                hits.append(f"{label}:{n}: exact value of .env {k}")
        if warn is not None and PHONE.search(line):
            warn.append(f"{label}:{n}: possible phone number")
    return hits


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default=".")
    repo = Path(ap.parse_args().repo).resolve()
    secrets = env_secrets(repo)
    findings: list[str] = []
    warnings: list[str] = []
    try:
        files = git(repo, "ls-files", "-co", "--exclude-standard", "-z").split("\0")
        tracked = set(git(repo, "ls-files", "-z").split("\0"))
        history = git(repo, "log", "--all", "-p", "--no-color", "--format=commit %H").splitlines()
        env_hist = git(repo, "log", "--all", "--name-only", "--format=", "--", ".env", "**/.env")
    except RuntimeError as exc:
        print(f"scan error: {exc}", file=sys.stderr)
        return 2
    if ".env" in tracked or env_hist.strip():
        findings.append(".env is tracked or appears in history")
    for rel in filter(None, files):
        p = repo / rel
        if not p.is_file() or p.stat().st_size > 5_000_000:
            continue
        try:
            text = p.read_text(errors="strict")
        except (UnicodeDecodeError, OSError):
            continue
        findings += scan_text(f"tree:{rel}", text, secrets, None if rel.endswith(".lock") else warnings)
    commit = "?"
    for i, line in enumerate(history, 1):
        if line.startswith("commit "):
            commit = line[7:19]
            continue
        if line.startswith("+") and not line.startswith("+++"):
            findings += scan_text(f"history:{commit}", line[1:], secrets)
    # the .env values themselves must never be printed; findings carry names only
    for f in sorted(set(findings)):
        print(f)
    for w in sorted(set(warnings))[:50]:
        print(f"warn: {w}")
    print(f"\n{len(set(findings))} finding(s), {len(set(warnings))} warning(s); {len(secrets)} .env value(s) checked; "
          f"{len(files)} files and {sum(1 for h in history if h.startswith('commit '))} commits scanned.")
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
