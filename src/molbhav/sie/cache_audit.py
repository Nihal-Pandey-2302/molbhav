"""Audit the read cache (bench/cache/reads) against the inputs tracked in git.

For every cache file: does it parse, is it a read-cache record in the format intake.read writes,
which input (and key variant) made it, is that input tracked in git, and does it hold anything
that looks like a secret or a home path. Then: does every tracked input have every key that
strict mode would look up (the plain key, plus the language=mr key for voice inputs that
fill_cache.hinted_languages says are read with the Marathi hint).

Only file bytes are hashed; no hold-out labels are read (rule 5).
Run: uv run python -m molbhav.sie.cache_audit [--json out.json]
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

from molbhav.intake.fill_cache import KIND_OF, hinted_languages
from molbhav.intake.read import WHISPER_LANGS, _cache_dir, cache_key

FIELDS = {"text", "read_by", "read_confidence", "lang", "source"}
READ_BY = {"sie_whisper", "sie_ocr", "sie_docling"}
SOURCES = {"voice", "photo", "pdf", "pdf_scan"}
SECRET = re.compile(
    r"/home/|/Users/|nihal|pandey|@gmail|sk-ant|sk-[A-Za-z0-9]{20}|hf_[A-Za-z0-9]{20}|"
    r"api[_-]?key|bearer\s|token|password|SIE_API_KEY",
    re.IGNORECASE,
)


def _git_lines(*args: str) -> list[str]:
    return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout.split(
        "\n"
    )


def _variants(kind: str) -> list[str]:
    return [""] + (
        [f"language={v}" for v in sorted(set(WHISPER_LANGS.values()))] if kind == "voice" else []
    )


def _media(paths: list[str]) -> list[tuple[str, Path]]:
    return [
        (KIND_OF[Path(p).suffix.lower()], Path(p))
        for p in paths
        if p and Path(p).suffix.lower() in KIND_OF and Path(p).is_file()
    ]


def main(argv: list[str]) -> None:
    d = _cache_dir() or Path("bench/cache/reads")
    tracked = _media(_git_lines("ls-files"))
    untracked_media = _media(_git_lines("ls-files", "--others"))  # untracked, ignored included
    ignored_media = _media(_git_lines("ls-files", "--others", "--ignored", "--exclude-standard"))
    origin: dict[str, tuple[str, str, str, bool]] = {}  # key -> (path, kind, variant, tracked)
    for group, is_tracked in ((ignored_media, False), (untracked_media, False), (tracked, True)):
        for kind, p in group:
            for v in _variants(kind):
                origin[cache_key(p, kind, v)] = (str(p), kind, v, is_tracked)

    cache_tracked = {Path(p).name for p in _git_lines("ls-files", str(d)) if p}
    rows = []
    for f in sorted(d.glob("*.json")):
        row: dict = {"file": str(f), "git": f.name in cache_tracked}
        try:
            rec = json.loads(f.read_text())
            row["parses"] = True
        except Exception as e:  # noqa: BLE001
            row.update(parses=False, error=str(e)[:100])
            rows.append(row)
            continue
        row["format_ok"] = (
            isinstance(rec, dict)
            and set(rec) == FIELDS
            and rec["read_by"] in READ_BY
            and rec["source"] in SOURCES
            and isinstance(rec["text"], str)
        )
        hits = sorted({m.group() for m in SECRET.finditer(f.read_text())})
        row["suspect"] = hits
        o = origin.get(f.stem)
        row["input"], row["kind"], row["variant"], row["input_tracked"] = o if o else (None,) * 4
        rows.append(row)

    # strict-mode coverage of tracked inputs under the roots fill_cache reads
    suppliers = {
        s["supplier_id"]: s["lang"] for s in json.loads(Path("world/suppliers.json").read_text())
    }
    missing = []
    for kind, p in tracked:
        if "inputs" not in p.parts:
            continue
        want = [""]
        if kind == "voice":
            try:
                hints = hinted_languages(p, suppliers)
            except (AttributeError, TypeError):  # a labels.json in another shape (bench/dryrun)
                hints = set()
            want += [f"language={WHISPER_LANGS[h]}" for h in hints if h in WHISPER_LANGS]
        for v in want:
            if not (d / f"{cache_key(p, kind, v)}.json").exists():
                root = (
                    "fill_cache root"
                    if p.parts[0] == "world" or p.parts[:2] == ("bench", "holdout")
                    else "other"
                )
                missing.append({"input": str(p), "kind": kind, "variant": v, "root": root})
    # voice inputs whose hinted key is absent though the plain key exists (not looked up today)
    voice_hint_absent = [
        str(p)
        for kind, p in tracked
        if kind == "voice" and not (d / f"{cache_key(p, kind, 'language=mr')}.json").exists()
    ]

    new = [r for r in rows if not r["git"]]
    ok = [
        r for r in new
        if r.get("parses") and r.get("format_ok") and r.get("input_tracked") and not r["suspect"]
    ]  # fmt: skip
    out = {
        "cache_files": len(rows),
        "untracked": len(new),
        "untracked_pass": [r["file"] for r in ok],
        "untracked_fail": [r for r in new if r not in ok],
        "tracked_inputs": len(tracked),
        "strict_missing": missing,
        "voice_without_mr_key": voice_hint_absent,
        "committed_files_bad": [
            r for r in rows if r["git"] and not (r.get("parses") and r.get("format_ok"))
        ],
        "orphans_all": [r["file"] for r in rows if r.get("input") is None],
        "detail_untracked": new,
    }
    if "--json" in argv:
        Path(argv[argv.index("--json") + 1]).write_text(
            json.dumps(out, ensure_ascii=False, indent=1)
        )
    print(
        f"cache files {len(rows)}, untracked {len(new)}: pass {len(ok)}, fail {len(new) - len(ok)}; "
        f"tracked inputs {len(tracked)}, strict-mode keys missing {len(missing)}; "
        f"orphan cache files (no input on disk) {len(out['orphans_all'])}"
    )
    for r in out["untracked_fail"]:
        print(
            "FAIL",
            r["file"],
            {
                k: r.get(k)
                for k in ("parses", "format_ok", "input", "variant", "input_tracked", "suspect")
            },
        )
    for m in missing:
        print("MISSING", m)
    sys.exit(0)


if __name__ == "__main__":
    main(sys.argv[1:])
