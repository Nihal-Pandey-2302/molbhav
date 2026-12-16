"""Every markdown table in README.md (and in each generated block) must render on GitHub: the header,
the separator and every row have the same number of columns, and the table starts after a blank
line or an HTML comment line. A separator with one extra column turns the whole table into a
paragraph of pipes on GitHub, which is what this guards against."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from molbhav.ui import readme

README = Path(__file__).resolve().parents[2] / "README.md"
SEP = re.compile(r"^\|(\s*:?-+:?\s*\|)+$")


def cells(line: str) -> int:
    """Number of cells in a table row: pipes outside code spans and not escaped separate cells."""
    s = line.strip()
    count, in_code, i = 0, False, 0
    while i < len(s):
        ch = s[i]
        if ch == "\\":
            i += 2
            continue
        if ch == "`":
            in_code = not in_code
        elif ch == "|" and not in_code:
            count += 1
        i += 1
    # a row "| a | b |" has 3 pipes and 2 cells; tolerate a row without the outer pipes
    lead, trail = s.startswith("|"), s.endswith("|") and not s.endswith("\\|")
    return count + 1 - lead - trail


def tables(text: str) -> list[tuple[int, list[str], str]]:
    """(first line number, table lines, line before the table) for tables outside code fences."""
    out, fence, cur, start, before = [], False, [], 0, ""
    lines = text.splitlines()
    for i, line in enumerate(lines, 1):
        if line.strip().startswith("```"):
            fence = not fence
        is_row = not fence and line.lstrip().startswith("|")
        if is_row:
            if not cur:
                start, before = i, lines[i - 2] if i > 1 else ""
            cur.append(line)
        elif cur:
            out.append((start, cur, before))
            cur = []
    if cur:
        out.append((start, cur, before))
    return out


def problems(text: str) -> list[str]:
    bad = []
    for start, rows, before in tables(text):
        b = before.strip()
        if b and not (b.startswith("<!--") and b.endswith("-->")):
            bad.append(f"line {start}: table not preceded by a blank or comment line: {b[:60]!r}")
        if len(rows) < 2 or not SEP.match(rows[1].strip()):
            bad.append(f"line {start}: second line is not a separator row")
            continue
        n = cells(rows[0])
        for j, r in enumerate(rows[1:], start + 1):
            if cells(r) != n:
                bad.append(f"line {j}: {cells(r)} columns, header has {n}")
    return bad


def test_cells_counts_code_spans_and_escapes():
    assert cells("| a | b |") == 2
    assert cells("|---|---|---|") == 3
    assert cells("| `x | y` | b |") == 2
    assert cells(r"| a \| b | c |") == 2


def test_problems_catches_the_known_bugs():
    extra_sep = "\n| a | b |\n|---|---|---|\n| 1 | 2 |\n"
    assert any("columns" in p for p in problems(extra_sep))
    glued = "Some text\n| a | b |\n|---|---|\n| 1 | 2 |\n"
    assert any("not preceded" in p for p in problems(glued))
    ok = "<!-- gen:x -->\n| a | b |\n|---|---|\n| 1 | 2 |\n"
    assert problems(ok) == []


@pytest.mark.parametrize("name", ["README.md", "docs/RESULTS.md", "docs/REPRODUCE.md", "docs/ARCHITECTURE.md"])
def test_readme_tables_render(name):
    text = (README.parent / name).read_text()
    assert tables(text), f"no tables found in {name}"
    assert problems(text) == []


@pytest.mark.parametrize("name", sorted(readme.BLOCKS))
def test_generated_block_tables_render(name):
    out = "\n" + readme.BLOCKS[name]() + "\n"
    assert problems(out) == []


def test_four_lines_open_the_readme():
    """The brief asks the README to start with Workflow / Input / Action / Proof. Each is its own list
    item so GitHub does not merge them into one paragraph, and they come right after the title."""
    lines = [x for x in README.read_text().splitlines() if x.strip()]
    assert lines[0].startswith("# ")
    for line, label in zip(lines[1:5], ("Workflow", "Input", "Action", "Proof"), strict=True):
        assert line.startswith(f"- **{label}:** "), line[:40]
    assert "Superlinked has permission to republish this project as an example." in "\n".join(lines[:12])
