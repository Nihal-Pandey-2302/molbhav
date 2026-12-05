"""The README's shape: a judge scores the project from the top of the page, the detail is collapsed, and
every link leads somewhere. These tests read README.md as committed and the generator that fills it."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import pytest

from molbhav.ui import readme

ROOT = Path(__file__).resolve().parents[2]
README = ROOT / "README.md"
LINK = re.compile(r"(?<!!)\[[^\]]*\]\(([^)\s]+)\)")


def prose(text: str) -> list[tuple[int, str]]:
    """(line number, line) for every line outside a code fence."""
    out, fence = [], False
    for i, line in enumerate(text.splitlines(), 1):
        if line.strip().startswith("```"):
            fence = not fence
            continue
        if not fence:
            out.append((i, line))
    return out


def slug(heading: str) -> str:
    """GitHub's anchor for a heading: code marks and punctuation dropped, lower case, spaces to hyphens."""
    h = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", heading).replace("`", "").strip().lower()
    return re.sub(r"[^\w\- ]", "", h).replace(" ", "-")


def headings(text: str) -> list[tuple[int, str]]:
    return [(len(m[1]), m[2]) for _, line in prose(text) if (m := re.match(r"^(#{1,6}) (.+)$", line))]


def section(text: str, title: str, level: int = 2) -> str:
    """The body under a heading, up to the next heading of the same or a higher level."""
    lines = text.splitlines()
    start = lines.index("#" * level + " " + title) + 1
    end = next((i for i in range(start, len(lines)) if re.match(rf"^#{{1,{level}}} ", lines[i])), len(lines))
    return "\n".join(lines[start:end])


@pytest.fixture(scope="module")
def text() -> str:
    return README.read_text()


def test_slug_matches_github():
    assert slug("Headline result: held-out negotiations") == "headline-result-held-out-negotiations"
    assert slug("Development stress set: `full`, baseline and `no_sie`") == "development-stress-set-full-baseline-and-no_sie"
    assert "#" + slug(readme.FROZEN_HEAD) == readme._anchor(readme.FROZEN_HEAD)


def test_generated_blocks_and_generator_agree(text):
    """Every block the generator fills is in the README once, and the README has no block the generator dropped
    (the intake-causes table moved out: the README links its file instead)."""
    opened = re.findall(r"<!-- gen:(\w+) -->", text)
    closed = re.findall(r"<!-- /gen:(\w+) -->", text)
    assert sorted(opened) == sorted(closed) == sorted(readme.BLOCKS)
    assert "causes" not in readme.BLOCKS
    assert "bench/results/intake-2026-12-02/CAUSES.md" in section(text, "Reading supplier messages: field extraction", 3)


def test_every_link_and_anchor_resolves(text):
    anchors = {slug(h) for _, h in headings(text)}
    bad = []
    for n, line in prose(text):
        for target in LINK.findall(line):
            if re.match(r"^(https?:|mailto:)", target):
                continue
            path, _, frag = target.partition("#")
            if not path:
                if frag not in anchors:
                    bad.append(f"line {n}: no heading for #{frag}")
            elif not (ROOT / path).exists():
                bad.append(f"line {n}: {path} does not exist")
    assert bad == []


def test_linked_files_are_committed(text):
    """A link to a file that only exists on this machine is a 404 on GitHub."""
    if subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--git-dir"], capture_output=True, check=False).returncode:
        pytest.skip("not a git checkout")
    paths = sorted({t.partition("#")[0] for _, line in prose(text) for t in LINK.findall(line)
                    if not re.match(r"^(https?:|mailto:|#)", t)})
    untracked = [p for p in paths if not subprocess.run(
        ["git", "-C", str(ROOT), "ls-files", "--", p.rstrip("/")], capture_output=True, text=True, check=False).stdout.strip()]
    assert untracked == []


def test_brief_table_comes_right_after_what_it_does(text):
    top = [h for level, h in headings(text) if level == 2]
    assert top[top.index("What it does") + 1] == "How this meets the Track 1 brief"
    assert "Submission checklist" not in top
    assert "docs/SUBMISSION.md" not in text
    rows = [r for r in section(text, "How this meets the Track 1 brief").splitlines() if r.startswith("|")][2:]
    groups = [r for r in rows if re.match(r"^\| \*\*[^|]+\*\* \| \|$", r)]
    items = [r for r in rows if r not in groups]
    # the brief: seven "your agent must" items, five "your demo must show" items, and the closest product
    assert (len(groups), len(items)) == (2, 13)
    assert all(LINK.search(r) or "`" in r.split("|")[2] for r in items), "each row points somewhere"


def test_detailed_results_are_collapsed(text):
    body = section(text, "Detailed results")
    subs = [h for level, h in headings(body) if level == 3]
    assert subs[0] == "How we measured" and readme.FROZEN_HEAD in subs and readme.POSTFREEZE_HEAD in subs
    for h in subs[1:]:
        s = section(body, h, 3).strip()
        m = re.match(r"^<details>\n<summary>([^\n]+)</summary>\n\n", s)
        assert m, f"{h}: body does not open with <details><summary>…</summary> and a blank line"
        assert s.endswith("\n\n</details>"), f"{h}: no blank line before </details>"
        assert not re.search(r"\d", m[1]), f"{h}: the summary line carries a number"
        assert s.count("<details>") == s.count("</details>") == 1
    assert "<details>" not in section(body, "How we measured", 3)
    assert text.count("<details>") == text.count("</details>") == len(subs) - 1


def test_mermaid_diagrams_stay_visible(text):
    assert text.count("```mermaid") == 3
    inside = False
    for line in text.splitlines():
        inside = (inside or line.startswith("<details>")) and not line.startswith("</details>")
        assert not (inside and line.startswith("```mermaid")), "a diagram is inside a collapsed block"


def _hold(c: str, name: str = "summary.json") -> dict:
    return json.loads((readme.HOLD[c] / name).read_text())["by_config"][c]


def test_proof_line_names_all_three_configurations():
    f, b, n = _hold("full"), _hold("baseline"), _hold("no_sie")
    line = readme.proof()
    assert line.startswith("- **Proof:** ") and "\n" not in line
    assert f"deal in {f['deals']}, " in line and f"inputs in {b['deals']}, " in line
    assert f"SIE taken out in {n['deals']}." in line
    for x in (f, b, n):
        assert readme._pct(x["mean_savings_vs_best_first_quote"]) in line
    assert f"found {f['unsupported_claims']} competitor-price statements" in line


def test_headline_table_is_amended_judge_only(text):
    block = readme.holdout()
    rows = [r for r in block.splitlines() if r.startswith("| `")]
    assert [r.split("|")[1].strip() for r in rows] == ["`full`", "`baseline`", "`no_sie`"]
    assert "frozen judge |" not in block
    f, n = _hold("full"), _hold("no_sie")
    more = 100 * (n["frontier_tokens"] - f["frontier_tokens"]) / f["frontier_tokens"]
    assert f"**What SIE adds.** With SIE taken out (`no_sie`), the same agent reached a deal in {n['deals']} of " in block
    assert f"{more:.1f}% more frontier tokens ({n['frontier_tokens']:,} against {f['frontier_tokens']:,}" in block
    assert block.count("- **Unsupported claims.**") == 1 and "The baseline's flagged claim" not in block
    assert "the hold-out was not re-run" in block
    anchors = {"#" + slug(h) for _, h in headings(text)}
    assert set(re.findall(r"\]\((#[^)]+)\)", block)) == {readme._anchor(readme.FROZEN_HEAD),
                                                        readme._anchor(readme.POSTFREEZE_HEAD)} <= anchors


def test_frozen_judge_block_shows_both_judges():
    block = readme.holdfrozen()
    rows = [r for r in block.splitlines() if re.match(r"^\| \w+, (amended|frozen) judge \|", r)]
    assert len(rows) == 6
    for c in readme.HOLD:
        fr = _hold(c, "summary.frozen-judge.json")
        row = next(r for r in rows if r.startswith(f"| {c}, frozen judge |"))
        assert [x.strip() for x in row.split("|")[5:7]] == [str(fr["limit_breaches"]), str(fr["unsupported_claims"])]
    assert "judge false positive" in block and "footnote loading charge" in block


def test_postfreeze_is_short_and_keeps_its_caveats():
    block = readme.postfreeze()
    assert not any(line.startswith("|") for line in block.splitlines()), "the run table moved to the run summaries"
    for phrase in ("The hold-out was not re-run", "read-cache misses", "no development stress numbers",
                   "The demo shows the pre-fix behaviour"):
        assert phrase in block
    after = readme.POSTFREEZE_RUNS[-1]
    for d in readme.POSTFREEZE_RUNS:
        n = json.loads((d / "summary.json").read_text())["by_config"]["full"]["unsupported_claims"]
        link = f"([`{d.name}`]({readme._rel(d / 'SUMMARY.md')}))"
        assert (f"{n} after `449e450` {link}" if d is after else f"{n} {link}") in block


def test_limitations_state_each_moved_fact(text):
    lim = re.sub(r"\s+", " ", section(text, "Limitations"))
    for fact in ("GLiNER2 returned nothing usable on Devanagari", "PaddleOCR-VL hallucinated on short slips",
                 "docling's OCR garbles Devanagari words", "Whisper's word error rate on real Marathi speech",
                 "blocked none of the veiled threats", "Suppliers are simulated", "the hold-out was not re-run"):
        assert fact in lim, fact
    assert "Where SIE models lost" not in section(text, "How it works")


def test_readme_names_only_what_was_built_and_shipped(text):
    """A guard model that was planned but never run, and how the video was narrated, are not in the README."""
    low = text.lower()
    for gone in ("qwen3guard", "own voice", "kokoro", "what the video does not hide"):
        assert gone not in low, gone


def test_generated_text_does_not_ask_git(monkeypatch):
    """The public repository has other commit ids than the development one. A generated block that asked git
    (which commit added a folder, what is an ancestor of what) would differ there and fail `readme --check`."""
    def no_git(*a, **k):
        raise AssertionError(f"a generated block ran a subprocess: {a}")

    monkeypatch.setattr(readme.subprocess, "run", no_git)
    assert readme.proof().startswith("- **Proof:** ")
    for name, fn in readme.BLOCKS.items():
        assert fn().strip(), name


def test_red_team_blocks_cite_only_ids_recorded_in_files():
    pinned = {p.read_text().strip()[:7] for p in readme.R.glob("*/PINNED_SHA")}
    for block in (readme.redteam(), readme.rtmulti()):
        code = block[block.index("Code: "):]
        assert set(re.findall(r"`([0-9a-f]{7,40})`", code)) <= pinned
        assert "committed in" not in code and "before the frozen commit" not in code
    assert readme.redteam().endswith("Code: these runs were not pinned to a commit.")
    assert readme.rtmulti().endswith(f"Code: both sides pinned at `{readme._sha(readme.R / 'rtm-live-full')}`, "
                                     f"not the frozen commit `{readme._sha(readme.HOLD['full'])}`.")


def test_published_files_name_no_path_outside_the_public_repo():
    """Three top-level paths of the development repository are not published. Nothing in the README, the docs,
    the demo or the screen's code and tests may point a reader at them."""
    if subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--git-dir"], capture_output=True, check=False).returncode:
        pytest.skip("not a git checkout")
    private = "|".join(("co" + "ord/", "CLAUDE" + r"\.md", "arch" + "ive/"))
    hits = subprocess.run(["git", "-C", str(ROOT), "grep", "-n", "-I", "-E", private, "--", "README.md", "docs",
                           "demo", "src/molbhav/ui", "tests/ui"], capture_output=True, text=True, check=False).stdout
    assert hits == ""
