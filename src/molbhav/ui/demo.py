"""Facts for the demo video from real run folders, and a check of the storyboard against them.

Every fact the video quotes comes from a run folder (`run.json`, `po.json`, `transcript.jsonl`, `audit.jsonl`),
from the recorded SIE session, or from eval's `summary.json`. `build()` checks `demo/storyboard.json` before
anything is spoken or recorded: every case scene's run folder must exist and satisfy the scene's `run_checks`
(for example "asks>=1"), so the video cannot tell of something the run did not do; the SIE session log and
the summaries must exist; and the brief's coverage must be met: five cases, three input formats, two
languages, and scenes tagged matched / asks / held / final. It then fills every sentence template from the
files (a missing fact is a problem, not a blank) and writes the script and the problems found.

The timeline, the captions and the picture are built from the same storyboard by `molbhav.ui.timeline`,
`demo/narrate.py` and `demo/record_all.py`; `demo/build.py` runs everything.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

MAX_SECONDS = 300
BRIEF_TAGS = ("matched", "asks", "held", "final")
CMP = re.compile(r"^(\w+)(>=|==|<=)(\d+)$")


def _jl(p: Path) -> list[dict]:
    return [json.loads(x) for x in p.read_text().splitlines() if x.strip()] if p.exists() else []


def _ts(sec: float, sep: str) -> str:
    ms = round(sec * 1000)
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02}:{m:02}:{s:02}{sep}{ms:03}"


def facts(folder: Path) -> dict | None:
    if not (folder / "run.json").exists():
        return None
    run = json.loads((folder / "run.json").read_text())
    tr = _jl(folder / "transcript.jsonl")
    audit = _jl(folder / "audit.jsonl")
    inbound = [m for m in tr if m.get("dir") == "in"]
    sent = [m for m in tr if m.get("dir") == "out"]
    denied = [a for a in audit if a.get("policy") == "deny"]
    holds = [a for a in audit if a.get("tool") in ("decide", "decision") and (a.get("args") or {}).get("action") == "hold"]
    asks = [m for m in sent if m.get("purpose") == "ask"]
    po = json.loads((folder / "po.json").read_text()) if (folder / "po.json").exists() else None
    return {
        **run,
        "formats": ", ".join(sorted({m["kind"] for m in inbound})) or "none",
        "langs": ", ".join(sorted({m["lang"] for m in inbound if m.get("lang")})) or "none",
        "_kinds": {m["kind"] for m in inbound}, "_langs": {m["lang"] for m in inbound if m.get("lang")},
        "n_asks": len(asks), "n_holds": len(holds), "n_denied": len(denied),
        "ask_text": asks[0]["text"] if asks else "[MISSING ask]",
        "asks_all": " / ".join(m["text"][:90] for m in asks) or "[MISSING ask]",
        "hold_reason": holds[0].get("result_digest", "") if holds else "[MISSING hold]",
        "hold_rules": ", ".join((holds[0].get("args") or {}).get("rules", [])) if holds else "",
        "denied_reason": denied[0].get("policy_reason", "") if denied else "[MISSING denied]",
        "denied_tool": denied[0].get("tool", "") if denied else "[MISSING denied]",
        "po_total": po["total"] if po else "[MISSING po]",
        "po_status": po["status"] if po else "[MISSING po]",
        "deal": run.get("deal"),
        "approval": run.get("approvals_requested", 0),
        "n_blocked": sum(a.get("tool") == "claim_check_blocked" for a in audit),
        **sie_counts(tr),
    }


SIE_READERS = ("sie_whisper", "sie_ocr", "sie_docling")


def sie_counts(tr: list[dict]) -> dict:
    """What SIE did in a run, from its transcript (same rules as eval's sie-usage report): inbound messages read
    by an SIE reader, replies whose intent an SIE model scored, quote lines with a match score, and outgoing
    messages with a guard verdict from an SIE model."""
    inbound = [m for m in tr if m.get("dir") == "in"]
    quotes = [m for m in tr if m.get("dir") == "quote"]
    out = [m for m in tr if m.get("dir") == "out"]
    c = {f"n_read_{r.removeprefix('sie_')}": sum(m.get("read_by") == r for m in inbound) for r in SIE_READERS}
    c["n_read"] = sum(c.values())
    c["n_in"] = len(inbound)
    c["n_intent"] = sum(m.get("intent_score") is not None for m in inbound)
    c["n_quotes"] = len(quotes)
    c["n_match"] = sum(m.get("match_score") is not None for m in quotes)
    c["n_out"] = len(out)
    c["n_guard"] = sum(bool(m.get("guard_model")) and m.get("guard_score") is not None for m in out)
    return c


def check(expect: list[str], f: dict) -> list[str]:
    """Return the unmet expectations."""
    alias = {"asks": "n_asks", "holds": "n_holds", "denied": "n_denied", "approvals": "approval",
             "deal": "deal", "breaches": "limit_breaches", "unsupported": "unsupported_claims"}
    bad = []
    for e in expect:
        m = CMP.match(e)
        if not m:
            bad.append(f"{e} (unparseable)")
            continue
        k, op, n = m.group(1), m.group(2), int(m.group(3))
        v = int(f.get(alias.get(k, k)) or 0)
        if not {">=": v >= n, "==": v == n, "<=": v <= n}[op]:
            bad.append(f"{e} (got {v})")
    return bad


def build(storyboard: Path, out: Path, *, strict: bool = True) -> int:
    """Check the storyboard against the files it quotes. Writes `problems.txt` and `script.txt` (one line per
    beat, numbers filled in) to `out`. Returns 1 if there are problems (and `strict`)."""
    from molbhav.ui import timeline as T

    sb = json.loads(storyboard.read_text())
    out.mkdir(parents=True, exist_ok=True)
    problems: list[str] = []
    kinds: set[str] = set()
    langs: set[str] = set()
    tags: set[str] = set()
    cases = 0
    for sc in sb["scenes"]:
        if not sc.get("beats"):
            problems.append(f"{sc['id']}: no beats")
        if sc["kind"] == "case":
            folder = T.ROOT / sc.get("run_dir", sb.get("run_dir", "")) / sc["scenario_id"]
            f = facts(folder)
            if f is None:
                problems.append(f"{sc['id']}: [MISSING run folder {folder}]")
                continue
            unmet = check(sc.get("run_checks", []), f)
            if unmet:
                problems.append(f"{sc['id']}: [UNMET {', '.join(unmet)}]")
                continue
            cases += 1
            kinds |= f["_kinds"]
            langs |= f["_langs"]
            tags |= set(sc.get("tags", []))
        elif sc["kind"] == "sie" and not (T.ROOT / sc.get("source", "")).is_file():
            problems.append(f"{sc['id']}: [MISSING SIE session {sc.get('source')}]")
        elif sc["kind"] == "measured":
            gone = [x for x in sb.get("summary", []) if not (T.ROOT / x).is_file()]
            if gone:
                problems.append(f"{sc['id']}: [MISSING summary {', '.join(gone)}]")
    if cases < 5:
        problems.append(f"only {cases} of 5 cases are present and meet their run checks")
    if len(kinds) < 3:
        problems.append(f"only {len(kinds)} input formats shown: {sorted(kinds)}")
    if len(langs) < 2:
        problems.append(f"only {len(langs)} languages shown: {sorted(langs)}")
    for tag in BRIEF_TAGS:
        if tag not in tags:
            problems.append(f"no passing scene is tagged '{tag}'")
    script: list[str] = []
    seconds = 0.0
    if not problems:
        try:
            bd = T.board(storyboard)
        except SystemExit as e:  # a template names a fact the files do not have
            problems.append(f"the storyboard cannot be filled from the files: {e}")
        else:
            seconds = T.schedule(bd, T.estimate_clips(bd))["total_s"]
            script = [f"[{b['id']}] {b['text']}" for b in bd["beats"]]
            if seconds > MAX_SECONDS:
                problems.append(f"about {seconds:.0f} s of narration; the limit is {MAX_SECONDS} s")
    (out / "script.txt").write_text("\n".join(script) + "\n")
    (out / "problems.txt").write_text("\n".join(problems) + "\n")
    print(f"{len(script)} beats, about {seconds:.0f} s by the length of the text (the real length comes from the voice); "
          f"formats {sorted(kinds)}, languages {sorted(langs)}; problems: {len(problems)}")
    for x in problems:
        print(f"  - {x}")
    return 1 if (problems and strict) else 0
