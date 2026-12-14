"""coord/ never goes public: nothing under bench/results or src may name it."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
# Runtime path constants that read coord/ but never print it into a published output.
ALLOWED = {"src/molbhav/eval/latency.py", "src/molbhav/eval/f3_gate.py"}
TEXT = {".md", ".json", ".jsonl", ".txt", ".py", ".log", ".csv", ".toml", ".html"}
PAT = re.compile(r"coord/")


def test_no_file_names_coord_paths():
    bad = []
    for base in ("bench/results", "src"):
        for p in (ROOT / base).rglob("*"):
            if not p.is_file() or p.suffix not in TEXT or "__pycache__" in p.parts:
                continue
            rel = p.relative_to(ROOT).as_posix()
            if rel in ALLOWED:
                continue
            try:
                txt = p.read_text(errors="ignore")
            except OSError:
                continue
            if PAT.search(txt):
                bad.append(rel)
    assert not bad, f"files naming coord/: {bad}"
