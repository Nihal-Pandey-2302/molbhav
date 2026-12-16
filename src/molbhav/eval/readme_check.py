"""Trace every figure in README.md, docs/RESULTS.md and docs/REPRODUCE.md to a file under bench/results/.

A figure is a number with at least two digits, a decimal point, a percent sign, a slash ratio or a
currency mark, found outside code fences. Dates, commit ids, scenario ids, versions, line numbers and
inline code are skipped. Each figure is matched against the numbers that appear in the result
files (their text, and for summary.json the values rendered as percentages and ratios). A figure
with no match is listed: either it is typed by hand, stale, or from a source this tool does not
read. Figures inside generated blocks are reported separately: `molbhav ui readme --check` is
the authority on those (they are filled by a script from named files). References to superseded
runs (g1-pin-*, g1-stress*, g3-*-first-pass) used as current are flagged too."""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
RESULTS = ROOT / "bench" / "results"
NUM = re.compile(r"(?<![\w./-])[-−]?\$?₹?\d[\d,]*(?:\.\d+)?(?:%|/\d[\d,]*)?")
DOCS = ("README.md", "docs/RESULTS.md", "docs/REPRODUCE.md", "docs/ARCHITECTURE.md")  # the long results moved out of the README on 2026-12-16
SUPERSEDED = re.compile(r"g1-pin-|g1-stress|g1-pre-|first-pass|rt-live-(?:full|baseline)")
SKIP_RUNS = ("g1-pin-", "g1-stress", "g1-pre-")  # superseded: not valid sources for current claims


def norm(tok: str) -> str:
    t = tok.replace(",", "").replace("−", "-").replace("$", "").replace("₹", "")
    t = t.removesuffix("%")
    if "/" in t:
        a, b = t.split("/")
        return f"{_n(a)}/{_n(b)}"
    return _n(t)


def _n(s: str) -> str:
    try:
        f = float(s)
    except ValueError:
        return s
    return str(int(f)) if f == int(f) else f"{f:.6g}"


def corpus(results: Path = RESULTS) -> set[str]:
    out: set[str] = set()
    for p in results.rglob("*"):
        if not p.is_file() or p.suffix not in (".md", ".json", ".jsonl", ".txt"):
            continue
        rel = p.relative_to(results).parts[0]
        if rel.startswith(SKIP_RUNS) or p.stat().st_size > 5_000_000:
            continue
        text = p.read_text(errors="replace")
        for m in NUM.finditer(text):
            out.add(norm(m.group(0)))
        if p.name.startswith("summary") and p.suffix == ".json":
            try:
                data = json.loads(text)
            except json.JSONDecodeError:
                continue
            _derive(data, out)
    return out


def _derive(node, out: set[str]) -> None:
    if isinstance(node, dict):
        for v in node.values():
            if isinstance(v, float) and abs(v) <= 1.5:
                out.add(_n(f"{100 * v:.1f}"))
                out.add(_n(f"{100 * v:.0f}"))
            _derive(v, out)
        if "deals" in node and "n" in node:
            out.add(f"{node['deals']}/{node['n']}")
        if "green" in node and "n" in node:
            out.add(f"{node['green']}/{node['n']}")
    elif isinstance(node, list):
        if len(node) == 2 and all(isinstance(x, float) for x in node):
            for x in node:
                out.add(_n(f"{100 * x:.1f}"))
        for v in node:
            _derive(v, out)


def figures(readme: str) -> list[tuple[int, str, str, bool]]:
    """(line number, token, line text, inside a generated block)"""
    out = []
    fence = gen = False
    for i, line in enumerate(readme.splitlines(), 1):
        if line.strip().startswith("```"):
            fence = not fence
            continue
        if "<!-- gen:" in line:
            gen = True
        if "<!-- /gen:" in line:
            gen = False
            continue
        if fence:
            continue
        scrub = re.sub(r"`[^`]*`", " ", line)
        scrub = re.sub(
            r"\b\d{4}-\d{2}-\d{2}\b|\b[0-9a-f]{7,40}\b|\b[Vv]?\d+\.\d+\.\d+\b", " ", scrub
        )
        scrub = re.sub(r"\b[a-z]+-?\d+(?:-[a-z0-9-]+)?\b", " ", scrub)  # ids like stress-01, demo1
        for m in NUM.finditer(scrub):
            tok = m.group(0)
            core = tok.lstrip("-−$₹")
            digits = re.sub(r"\D", "", core)
            if len(digits) >= 2 or "." in core or "%" in core or "/" in core or tok[0] in "$₹":
                out.append((i, tok, line.strip(), gen))
    return out


def check(readme_path: Path = ROOT / "README.md", results: Path = RESULTS, known: set[str] | None = None) -> dict:
    text = readme_path.read_text()
    known = known if known is not None else corpus(results)
    unmatched, matched, in_gen = [], 0, 0
    for i, tok, line, gen in figures(text):
        if gen:
            in_gen += 1
            continue
        if norm(tok) in known:
            matched += 1
        else:
            unmatched.append((i, tok, line[:160]))
    stale = [
        (i, line.strip()[:160])
        for i, line in enumerate(text.splitlines(), 1)
        if SUPERSEDED.search(line)
    ]
    return {
        "matched": matched,
        "in_generated_blocks": in_gen,
        "unmatched": unmatched,
        "superseded_refs": stale,
    }


def check_all(root: Path = ROOT, results: Path = RESULTS, docs: tuple[str, ...] = DOCS) -> dict:
    """`check` over every document in `docs` (a missing file is listed, not an error: the README is the only required one).
    Same shape as `check`, with each line reference written `file:line`, plus `files`: {file: matched count or None if absent}."""
    known = corpus(results)
    agg: dict = {"matched": 0, "in_generated_blocks": 0, "unmatched": [], "superseded_refs": [], "files": {}}
    for rel in docs:
        p = root / rel
        if not p.is_file():
            agg["files"][rel] = None
            continue
        r = check(p, results, known)
        agg["files"][rel] = {"matched": r["matched"], "unmatched": len(r["unmatched"]), "in_generated_blocks": r["in_generated_blocks"]}
        agg["matched"] += r["matched"]
        agg["in_generated_blocks"] += r["in_generated_blocks"]
        agg["unmatched"] += [(f"{rel}:{i}", t, c) for i, t, c in r["unmatched"]]
        agg["superseded_refs"] += [(f"{rel}:{i}", c) for i, c in r["superseded_refs"]]
    return agg


TALK_DOCS = ("docs/pitch-draft.md", "docs/judge-qa.md")
F4 = re.compile(r"⟨F4: ([^⟩]*)⟩")


def check_talk(root: Path = ROOT, results: Path = RESULTS, docs: tuple[str, ...] = TALK_DOCS) -> dict:
    """`check_all` over the talk documents, plus: every `⟨F4: key⟩` names a slot the deck reads (`deck_finals.SLOTS`) or one of the
    pitch keys derived from them. A free-text placeholder (a phrase, not a key) is listed under `free_text`: it has no producer."""
    from molbhav.ui import deck_finals

    known_keys = set(deck_finals.SLOTS) | {"sie_depth_models", "sie_depth_calls", "sie_depth_share_pct", "competitor_line"}
    port = re.compile(r"(?<=[\s(]):\d{4,5}\b")  # ":8443" is a port, not a figure
    stripped = {}
    for rel in docs:
        p = root / rel
        if p.is_file():
            stripped[rel] = port.sub(" ", F4.sub(" ", p.read_text()))
    import tempfile

    with tempfile.TemporaryDirectory() as d:
        for rel, t in stripped.items():
            q = Path(d) / rel
            q.parent.mkdir(parents=True, exist_ok=True)
            q.write_text(t)
        res = check_all(Path(d), results, docs)
    res["unknown_keys"], res["free_text"], res["keys"] = [], [], 0
    for rel in docs:
        p = root / rel
        if not p.is_file():
            continue
        for i, line in enumerate(p.read_text().splitlines(), 1):
            for m in F4.finditer(line):
                res["keys"] += 1
                k = m.group(1).strip()
                if re.fullmatch(r"[a-z_0-9]+", k):
                    if k not in known_keys and k != "key":  # "key" is the prose example in the pitch preface
                        res["unknown_keys"].append((f"{rel}:{i}", k))
                else:
                    res["free_text"].append((f"{rel}:{i}", k))
    return res


def render(res: dict, command: str, exit_code: int) -> str:
    L = [
        "# README number check",
        "",
        (
            f"Command: `{command}` (exit {exit_code}). Generated by `molbhav eval readme-check`; do "
            "not edit. Every figure in the documents above, outside a generated block, is looked up among the numbers in "
            "`bench/results/` (superseded runs g1-pin-*, g1-stress*, g1-pre-* excluded)."
        ),
        "",
        *(
            ["- documents checked: " + ", ".join(
                f"`{f}` ({'absent' if v is None else str(v['matched']) + ' matched, ' + str(v['unmatched']) + ' unmatched, ' + str(v['in_generated_blocks']) + ' in generated blocks'})"
                for f, v in res["files"].items())]
            if res.get("files") else []
        ),
        f"- figures matched to a result file: {res['matched']}",
        (
            f"- figures inside generated blocks (checked by `molbhav ui readme --check`): "
            f"{res['in_generated_blocks']}"
        ),
        f"- unmatched figures: {len(res['unmatched'])}",
        f"- lines naming superseded runs: {len(res['superseded_refs'])}",
        "",
    ]
    if res["unmatched"]:
        L += [
            "## Unmatched figures (hand-typed, stale or unreadable by this tool)",
            "",
            "| file:line | figure | context |",
            "|---|---|---|",
        ]
        L += [f"| {i} | `{t}` | {c.replace('|', '/')} |" for i, t, c in res["unmatched"]]
        L.append("")
    if res["superseded_refs"]:
        L += ["## Lines naming superseded runs", ""]
        L += [f"- {i}: {c}" if isinstance(i, str) else f"- line {i}: {c}" for i, c in res["superseded_refs"]]
    return "\n".join(L) + "\n"
