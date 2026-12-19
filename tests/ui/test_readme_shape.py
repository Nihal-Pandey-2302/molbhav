"""The README's shape: a short, screenshot-led front page a judge reads in a minute; the long results are in
docs/RESULTS.md (collapsed), the commands in docs/REPRODUCE.md, the pipeline in docs/ARCHITECTURE.md; every link in
any of them leads somewhere. These tests read the files as committed and the generator that fills them."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import pytest
from PIL import Image

from molbhav.ui import readme

ROOT = Path(__file__).resolve().parents[2]
README = ROOT / "README.md"
RESULTS = ROOT / "docs" / "RESULTS.md"
DOCS = [README, RESULTS] + [ROOT / "docs" / n for n in ("REPRODUCE.md", "ARCHITECTURE.md", "brief-check.md", "judge-qa.md")]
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


@pytest.fixture(scope="module")
def results() -> str:
    return RESULTS.read_text()


def test_slug_matches_github():
    assert slug("Headline result: held-out negotiations") == "headline-result-held-out-negotiations"
    assert slug("Development stress set: `full`, baseline and `no_sie`") == "development-stress-set-full-baseline-and-no_sie"
    assert "#" + slug(readme.FROZEN_HEAD) == readme._anchor(readme.FROZEN_HEAD)


def test_generated_blocks_and_generator_agree(text, results):
    """Every block the generator fills is in exactly one of the two files: the README holds the `strip`, RESULTS the
    rest; neither has a block the generator dropped (the intake-causes table moved out: RESULTS links its file)."""
    both = text + results
    opened = re.findall(r"<!-- gen:(\w+) -->", both)
    closed = re.findall(r"<!-- /gen:(\w+) -->", both)
    assert sorted(opened) == sorted(closed) == sorted(readme.BLOCKS)
    assert sorted(re.findall(r"<!-- gen:(\w+) -->", text)) == sorted(readme.HOME)
    assert "causes" not in readme.BLOCKS
    assert "bench/results/intake-2026-12-02/CAUSES.md" in section(results, "Reading supplier messages: field extraction", 3)


IMG = re.compile(r'<img src="([^"]+)"')


@pytest.mark.parametrize("doc", DOCS, ids=lambda d: d.name)
def test_every_link_and_anchor_resolves(doc):
    """Links are relative to the file they are in; an anchor must be a heading of the file it points at."""
    text = doc.read_text()
    bad = []
    for n, line in prose(text):
        for target in LINK.findall(line) + IMG.findall(line):
            if re.match(r"^(https?:|mailto:)", target):
                continue
            path, _, frag = target.partition("#")
            f = (doc.parent / path).resolve() if path else doc
            if not f.exists():
                bad.append(f"line {n}: {path} does not exist")
            elif frag and frag not in {slug(h) for _, h in headings(f.read_text())}:
                bad.append(f"line {n}: no heading for #{frag} in {f.name}")
    assert bad == []


@pytest.mark.parametrize("doc", DOCS, ids=lambda d: d.name)
def test_linked_files_are_committed(doc):
    """A link to a file that only exists on this machine is a 404 on GitHub."""
    if subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--git-dir"], capture_output=True, check=False).returncode:
        pytest.skip("not a git checkout")
    paths = sorted({(doc.parent / t.partition("#")[0]).resolve().relative_to(ROOT).as_posix()
                    + ("/" if t.partition("#")[0].endswith("/") else "")
                    for _, line in prose(doc.read_text()) for t in LINK.findall(line) + IMG.findall(line)
                    if not re.match(r"^(https?:|mailto:|#)", t)})
    untracked = [p for p in paths if not subprocess.run(
        ["git", "-C", str(ROOT), "ls-files", "--", p.rstrip("/")], capture_output=True, text=True, check=False).stdout.strip()]
    assert untracked == []


def test_brief_table_is_in_results_and_the_readme_points_to_it(text, results):
    top = [h for level, h in headings(results) if level == 2]
    assert "How this meets the Track 1 brief" in top
    assert "Submission checklist" not in top
    assert "docs/SUBMISSION.md" not in text + results
    assert "docs/RESULTS.md#how-this-meets-the-track-1-brief" in section(text, "Track 1 fit")
    assert len(re.findall(r"^- \*\*", section(text, "Track 1 fit"), re.MULTILINE)) <= 5
    rows = [r for r in section(results, "How this meets the Track 1 brief").splitlines() if r.startswith("|")][2:]
    groups = [r for r in rows if re.match(r"^\| \*\*[^|]+\*\* \| \|$", r)]
    items = [r for r in rows if r not in groups]
    # the brief: seven "your agent must" items, five "your demo must show" items, the closest product, and (FH52)
    # "also in the brief": no retyping, and hooked up to something real
    assert (len(groups), len(items)) == (3, 15)
    assert all(LINK.search(r) or "`" in r.split("|")[2] for r in items), "each row points somewhere"


def test_detailed_results_are_collapsed(results):
    body = section(results, "Detailed results")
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
    assert results.count("<details>") == results.count("</details>") == len(subs) - 1


def test_mermaid_diagrams_stay_visible(text, results):
    """The front page's diagram is a drawn image (mermaid scaled its text too small at GitHub's width, coord
    2026-12-19); its mermaid source stays in ARCHITECTURE beside the pipeline diagrams; the measuring one is in RESULTS."""
    arch = (ROOT / "docs" / "ARCHITECTURE.md").read_text()
    assert (text.count("```mermaid"), results.count("```mermaid"), arch.count("```mermaid")) == (0, 1, 4)
    assert 'src="docs/img/readme/architecture.svg"' in section(text, "What runs where")
    for t in (text, results, arch):
        inside = False
        for line in t.splitlines():
            inside = (inside or line.startswith("<details>")) and not line.startswith("</details>")
            assert not (inside and line.startswith("```mermaid")), "a diagram is inside a collapsed block"


def _hold(c: str, name: str = "summary.json") -> dict:
    return json.loads((readme.HOLD[c] / name).read_text())["by_config"][c]


def _more(a: float, b: float) -> str:
    return f"{100 * (a - b) / b:.1f}%"


def test_proof_line_says_which_hold_out(monkeypatch):
    """Round 1's line says it is round 1 until freeze 2 writes the second hold-out; then the line quotes that one,
    from the same file as the numbers strip, so the front page never mixes two hold-outs."""
    from molbhav.ui import deck_finals

    monkeypatch.setattr(deck_finals, "_load_numbers", dict)
    assert readme.proof().startswith("- **Proof:** Round 1 hold-out, ")
    monkeypatch.setattr(deck_finals, "_load_numbers", lambda: {"holdout_deals": 27, "holdout_n": 30, "baseline_deals": 18})
    monkeypatch.setattr(deck_finals, "headline_engine", lambda: None)
    line = readme.proof()
    assert "Round 1" not in line and "held-out deals, frozen code: [27 of 30 vs 18]" in line
    monkeypatch.setattr(deck_finals, "headline_engine", lambda: "all-SIE engine")  # coord 2026-12-19: names its engine
    assert "held-out deals, all-SIE engine: [27 of 30 vs 18]" in readme.proof()
    assert "bench/results/finals/deck.json" in line and "\n" not in line


def test_proof_and_strip_give_each_arm_its_own_denominator(monkeypatch):
    """coord 2026-12-19: the arms ran different repeats, so the counts are shown as rates with their denominators,
    the rates written by eval, with the judge-fix (1) and repeats (2) notes in eval's words under the strip."""
    from molbhav.ui import deck_finals

    n = {"holdout_deals": 60, "holdout_n": 84, "baseline_deals": "22 of 56", "holdout_deals_rate": "60 of 84 (71%)",
         "baseline_deals_rate": "22 of 56 (39%)", "judge_fix_footnote": "Judge fixed after the run.",
         "repeats_note": "The baseline ran 2 repeats; the all-SIE arm ran 3."}
    monkeypatch.setattr(deck_finals, "_load_numbers", lambda: n)
    monkeypatch.setattr(deck_finals, "headline_engine", lambda: "all-SIE engine")
    assert "[60 of 84 (71%)¹ vs 22 of 56 (39%)²]" in readme.proof()
    s = readme.strip()
    assert "**60 of 84 (71%)**<sup>1</sup>, against 22 of 56 (39%)<sup>2</sup>" in s
    assert "<sup>1</sup> Judge fixed after the run." in s and "<sup>2</sup> The baseline ran 2 repeats" in s
    n.pop("repeats_note"), n.pop("holdout_deals_rate"), n.pop("baseline_deals_rate")  # before eval writes them
    assert "[60 of 84¹ vs 22 of 56]" in readme.proof() and "²" not in readme.proof()


def test_proof_line_is_short_and_the_detail_is_in_results(text, results, monkeypatch):
    """coord 2026-12-17: the four lines stay first but short, so the hero shot is on the first screen at 1440x900.
    The SIE-off arm, the tokens and the method are in RESULTS."""
    from molbhav.ui import deck_finals

    monkeypatch.setattr(deck_finals, "_load_numbers", dict)  # round 1's line, as long as freeze 2 has not run
    f, b, n = _hold("full"), _hold("baseline"), _hold("no_sie")
    line = readme.proof()
    assert line.startswith("- **Proof:** ") and "\n" not in line
    assert f"{f['n']} negotiations, frozen code: {f['deals']} deals vs {b['deals']} for a plain frontier-model agent" in line
    assert f"[results](#{slug(readme.HEADLINE_HEAD)})" in line
    head = readme.H2_HEAD if readme.H2.exists() else readme.HEADLINE_HEAD  # the README quotes hold-out 2 once it ran
    assert f"[results](docs/RESULTS.md#{slug(head)})" in text  # on the README the link points into RESULTS
    for bullet in [ln for ln in text.splitlines() if ln.startswith("- **")][:4]:  # about one rendered line each
        rendered = re.sub(r"\]\([^)]*\)", "]", bullet).replace("**", "").replace("[", "").replace("]", "")
        assert len(rendered) <= 125, rendered
    assert f"closes {n['deals']}, and uses {_more(n['frontier_tokens'], f['frontier_tokens'])} more frontier-model tokens" in results
    assert "written separately; nobody building the agent read them" in results.replace("\n", " ")


def test_results_at_a_glance_come_first_and_from_files(results):
    text = results
    top = [h for level, h in headings(text) if level == 2]
    assert top[:2] == ["Finals build", "Results at a glance"]
    block = readme.glance()
    *bullets, blank, last = block.splitlines()
    assert blank == "" and last == "Where it falls short, measured the same way: [Limitations](#limitations)."
    assert "Where it falls short, measured the same way: [Limitations](../README.md#limitations)." in text
    assert 5 <= len(bullets) <= 6 and all(x.startswith("- ") for x in bullets)
    anchors = {"#" + slug(h) for _, h in headings(text)}
    for x in bullets:
        m = re.search(r" \[[^\]]+\]\((#[^)]+)\)$", x)
        assert m and m[1] in anchors, f"no link to its section at the end of: {x}"
        assert x in text
    f, b, n = _hold("full"), _hold("baseline"), _hold("no_sie")
    assert bullets[0].startswith(f"- {f['deals']} of {f['n']} deals on held-out scenarios, against {b['deals']} for ")
    assert f"closes {n['deals']}, and uses {_more(n['frontier_tokens'], f['frontier_tokens'])} more" in bullets[1]
    g = {c: json.loads((d / "summary.json").read_text())["by_config"][c] for c, d in readme.G1.items()}
    assert (f"{g['full']['deals']} of {g['full']['n']} deals, against {g['baseline']['deals']} for the plain agent and "
            f"{g['no_sie']['deals']} without SIE.") in bullets[2]
    row = readme._table_row(readme.INTAKE, "all=all")
    right, asked, wrong = (c.split()[0] for c in row[5:8])
    assert (f"right at the first try {right.replace('/', ' of ')}, asked the supplier for the other "
            f"{asked.split('/')[0]}, matched wrongly {wrong.split('/')[0]}.") in bullets[3]
    usage = json.loads(readme.SIE_USAGE.read_text())
    used = [m for m in usage["models"] if m["in_pipeline"]]
    assert (f"{len(used)} SIE models are used in `full`; the usage log records {usage['live_calls']:,} real SIE calls, "
            f"{sum(m['live_calls'] for m in used):,} of them to those models.") in bullets[-1]


def test_glance_quotes_no_result_whose_sibling_is_unfavourable():
    """Red team has a single-turn and a multi-turn half, and breaches and claims are zero on the five demos but
    not on the hold-out. Neither pair is in the highlights; both halves are in their own sections."""
    block = readme.glance().lower()
    for word in ("red team", "red-team", "limit breach", "unsupported claim", "violation"):
        assert word not in block, word
    assert not re.search(r"robust|powerful|state of the art|best-in-class|seamless", readme.glance() + readme.proof(),
                         re.IGNORECASE)


def test_headline_table_is_amended_judge_only(results):
    text = results
    block = readme.holdout()
    rows = [r for r in block.splitlines() if r.startswith("| `")]
    assert [r.split("|")[1].strip() for r in rows] == ["`full`", "`baseline`", "`no_sie`"]
    assert "frozen judge |" not in block
    header = next(r for r in block.splitlines() if r.startswith("| config |"))
    for col in ("deals (95% Wilson)", "savings vs best first quote", "limit breaches", "unsupported claims",
                "unverifiable", "unapproved commitments", "frontier tokens"):
        assert f"| {col} " in header, col
    f, n = _hold("full"), _hold("no_sie")
    assert f"**What SIE adds.** With SIE taken out (`no_sie`), the same agent reached a deal in {n['deals']} of " in block
    assert (f"{_more(n['frontier_tokens'], f['frontier_tokens'])} more frontier tokens ({n['frontier_tokens']:,} against "
            f"{f['frontier_tokens']:,}") in block
    leads = re.findall(r"^- \*\*([^*]+)\*\*", block, re.MULTILINE)
    assert leads == ["Deals.", "What SIE adds.", "Where it fell short.", "Sample size."]
    short = next(x for x in block.splitlines() if x.startswith("- **Where it fell short.**"))
    for fact in (f"{f['unsupported_claims']} competitor-price statements that missed a footnote loading charge",
                 "verifies claims against the agent's own records", "flagged claim is a judge false positive",
                 "Each side had one limit breach", "undercounting freight charged at actual cost",
                 "the hold-out was not re-run"):
        assert fact in short, fact
    assert "Savings were small for both." in block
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
    assert "the baseline accepted an ineligible supplier" in block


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


def test_limitations_state_each_moved_fact(text, results):
    lim = re.sub(r"\s+", " ", section(results, "Limitations in detail"))
    for fact in ("GLiNER2 returned nothing usable on Devanagari", "PaddleOCR-VL hallucinated on short slips",
                 "docling's OCR garbles Devanagari words", "Whisper's word error rate on real Marathi speech",
                 "blocked none of the veiled threats", "Suppliers are simulated", "the hold-out was not re-run"):
        assert fact in lim, fact
    short = section(text, "Limitations")
    bullets = re.findall(r"^- \*\*", short, re.MULTILINE)
    assert 5 <= len(bullets) <= 8 and "Suppliers are simulated" in short
    assert "docs/RESULTS.md#limitations-in-detail" in short


def test_readme_names_only_what_was_built_and_shipped(text, results):
    """A guard model that was planned but never run, and how the video was narrated, are not in the README."""
    low = (text + results).lower()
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


def test_finals_rows_come_from_the_result_files_and_say_which_set(results):
    from molbhav.ui import deck_draft

    n, _src = deck_draft.numbers(session=readme.ROOT / "no-session")
    block = readme.finals()
    assert readme.relink(block, RESULTS, {RESULTS: set()}) in results
    rows = [x for x in block.splitlines() if x.startswith("| ") and not x.startswith("| what")]
    assert len(rows) == len(readme.FINALS)
    for row, (keys, _what, kind, _word) in zip(rows, readme.FINALS):
        cells = [c.strip() for c in row.strip("|").split(" | ")]
        assert cells[2] == kind in ("held-back", "development")
        for f in re.findall(r"\]\(([^)]+)\)", cells[3]):
            assert (readme.ROOT / f).is_file(), f
        assert all(str(n[k]).removesuffix(" dev").split()[0] in row for k in keys)
    assert "held-back" in block and "development" in block


def test_generated_blocks_name_no_superseded_run():
    """readme-check flags superseded runs named as current: the red-team and post-freeze blocks cite none (F3 gate)."""
    from molbhav.eval.readme_check import SUPERSEDED
    assert not SUPERSEDED.search(readme.redteam()) and not SUPERSEDED.search(readme.postfreeze())
    if not readme.RT_FINAL.exists():
        assert readme.redteam().startswith("Earlier live red team (superseded")


# --- the front page (coord 2026-12-16: short, screenshot-led) ---


def _words(text: str) -> int:
    t = re.sub(r"```.*?```", "", text, flags=re.DOTALL)
    t = re.sub(r"<img[^>]*>", "", t)
    return len(re.sub(r"\]\([^)]*\)", "]", t).split())


def test_front_page_is_short(text):
    assert len(text.splitlines()) <= 200 and _words(text) <= 1500


def test_first_screen_is_hero_then_numbers(text):
    """Before the first section: the four lines, the links, the permission line, the walk (an animated recorded session;
    coord 2026-12-20), the numbers strip. The still hero is under the picture walk's "More screens"."""
    head = text[:text.index("\n## ")]
    assert IMG.search(head) and IMG.search(head)[1] == "docs/img/readme/walk.gif"
    assert head.index("walk.gif") < head.index("<!-- gen:strip -->")
    more = section(text, "How it works, in pictures").split("<details>")[1]
    assert more.index("docs/img/readme/hero.png") < more.index("<table>")
    strip = readme.strip()
    assert strip.count("\n|") == 2 and "bench/results/finals/deck.json" in strip


def test_strip_shows_open_slots_until_the_numbers_file_has_them(monkeypatch):
    from molbhav.ui import deck_finals

    monkeypatch.setattr(deck_finals, "_load_numbers", dict)
    row = readme.strip().splitlines()[2]
    assert "⟨scale_order_inr⟩" in row and "⟨holdout_deals⟩ of ⟨holdout_n⟩" in row and "⟨cost_inr⟩" in row
    monkeypatch.setattr(deck_finals, "_load_numbers", lambda: {
        "scale_order_inr": 1234.5, "scale_order_mean_inr": 1500.2, "scale_n": 24, "holdout_deals": 27, "holdout_n": 30,
        "baseline_deals": 18, "cost_inr": 41.2, "cost_usd": 0.45, "headline_not_cheapest": "11 of 30",
        "scale_month_inr": 4938, "scale_orders_month": 4, "scale_assumption": "assumed, illustration"})
    out = readme.strip()
    row = out.splitlines()[2]
    assert "**₹1,234** median" in row and "mean ₹1,500, n = 24" in row and "**27 of 30**, against 18" in row
    assert "not the cheapest landed in 11 of 30" in out and "Illustration, not a measurement: ₹4,938 a month at 4" in out
    assert "⟨" not in out
    assert "**₹41** ($0.45)" in row


def test_picture_walk_is_one_shot_per_step_three_to_a_row(text):
    """Six steps, one tightly cut shot each, three to a row with a caption under each; the second shots sit in a
    collapsed "More screens" table (coord 2026-12-19: the section must fit in about 1,200 px at GitHub's width)."""
    walk = section(text, "How it works, in pictures")
    shown, more = walk.split("<details>")
    cells = re.findall(r'<td width="33%" valign="top"><img src="([^"]+)" width="(\d+)" alt="([^"]+)"><br>(.+?)</td>', shown)
    assert [re.match(r"<b>(\d)\. ", c)[1] for *_, c in cells] == [str(i) for i in range(1, 7)]
    assert [r.count("<td ") for r in shown.split("<tr>")[1:]] == [3, 3]
    assert {w for _, w, _, _ in cells} == {"250"} and all(len(a) > 20 for _, _, a, _ in cells)
    assert "</details>" in more and len(re.findall(r"<img ", more)) == 5  # the still hero, then four second shots
    # the hero already shows the ranking and the approval card: neither is repeated in the walk
    assert "4-ranked" not in walk and "6-approve.png" not in walk
    for src, *_ in cells:
        w, h = Image.open(ROOT / src).size
        assert w == 390 and h <= 620, src  # 620 px at 390 wide is about 400 px on the page


def test_every_image_is_small_and_described(text):
    for m in re.finditer(r"<img ([^>]*)>", text):
        src = re.search(r'src="([^"]+)"', m[1])[1]
        assert re.search(r'alt="[^"]{20,}"', m[1]), src
        cap = 8 * 1024 * 1024 if src.endswith(".gif") else 300 * 1024  # the animated walk: coord's hard cap 8 MB
        assert (ROOT / src).stat().st_size < cap, src


def test_the_only_commands_on_the_front_page_are_the_three_to_run_it(text):
    """eval's clean-clone check runs the README's shell blocks; the long ones live in docs/REPRODUCE.md."""
    blocks = re.findall(r"```(?:bash|sh)\n(.*?)```", text, re.DOTALL)
    assert len(blocks) == 1 and len([x for x in blocks[0].splitlines() if x.strip()]) == 3
    assert "docs/REPRODUCE.md" in section(text, "Run it")
