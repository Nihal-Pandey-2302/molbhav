"""Demo captions and a recording plan from a storyboard and real run folders.

Every caption fact comes from a run folder (`run.json`, `po.json`, `transcript.jsonl`, `audit.jsonl`)
or from eval's `summary.json`. A scene may state `expect` checks (e.g. "asks>=1"); if a run doesn't
satisfy them, or a run folder is missing, the caption becomes a visible `[MISSING ...]` or
`[UNMET ...]` line and the build exits 1, so the video can't claim something the run didn't do.
The build also checks the brief's coverage: five cases, three input formats, two languages, and
the tags matched / asks / held / final.

A scene may also carry `sie_captions`: a second caption line (green, at the bottom of the caption bar) naming the
SIE model doing each step, with counts from the same run folder (`n_read_<reader>`, `n_intent`, `n_match`,
`n_guard`). A `kind: "sie"` scene shows a recorded live SIE session (`source`, a console.txt); the build fails if
that file is missing.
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


class _Safe(dict):
    def __missing__(self, key: str) -> str:
        return f"[MISSING {key}]"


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


def comparison(summary: dict | None) -> dict | None:
    if not summary:
        return None
    by = summary.get("by_config") or {}
    rows = []
    for cfg, a in by.items():
        sav = a.get("mean_savings_vs_best_first_quote")
        rows.append(f"{cfg}: deals {a['deals']}/{a['n']}, limit breaches {a['limit_breaches']}, "
                    f"unsupported claims {a['unsupported_claims']}"
                    + (f", mean saving vs best first quote {100 * sav:.1f}%" if sav is not None else ""))
    return {"rows": "; ".join(rows), "n": max((a["n"] for a in by.values()), default=0),
            "source": f"{summary.get('run_id')}/summary.json"}


def build(storyboard: Path, out: Path, *, strict: bool = True) -> int:
    sb = json.loads(storyboard.read_text())
    total = sum(s["seconds"] for s in sb["scenes"])
    if total > MAX_SECONDS:
        raise SystemExit(f"storyboard is {total}s; limit is {MAX_SECONDS}s")
    run_dir = Path(sb["run_dir"])
    raw = sb.get("summary", "")
    paths = [Path(x) for x in (raw if isinstance(raw, list) else [raw])]
    parts = [json.loads(x.read_text()) for x in paths if x.is_file()]
    summary = None
    if parts and len(parts) == len(paths):  # several single-config summaries are merged into one comparison
        summary = {"run_id": "+".join(x.get("run_id", "?") for x in parts),
                   "by_config": {c: v for x in parts for c, v in (x.get("by_config") or {}).items()}}
    out.mkdir(parents=True, exist_ok=True)
    cues, sie_cues, t, problems, plan = [], [], 0.0, [], ["# Recording plan\n"]
    kinds: set[str] = set()
    langs: set[str] = set()
    tags: set[str] = set()
    cases = 0
    for sc in sb["scenes"]:
        f: dict | None = {}
        note = ""
        if sc["kind"] == "case":
            folder = Path(sc.get("run_dir", run_dir)) / sc["scenario_id"]
            f = facts(folder)
            if f is None:
                note = f"[MISSING run folder {folder}]"
            else:
                unmet = check(sc.get("expect", []), f)
                if unmet:
                    note = f"[UNMET {', '.join(unmet)}]"
                else:
                    cases += 1
                    kinds |= f["_kinds"]
                    langs |= f["_langs"]
                    tags |= set(sc.get("tags", []))
            plan.append(f"- **{sc['id']}** ({sc['seconds']}s): `molbhav ui serve --db {folder}/run.db "
                        f"--run {f['run_id'] if f else '<run_id>'}`, thread for the case")
        elif sc["kind"] == "comparison":
            f = comparison(summary)
            if f is None:
                note = "[MISSING summary.json]"
            plan.append(f"- **{sc['id']}** ({sc['seconds']}s): show the SUMMARY.md of {sb.get('summary')}")
        elif sc["kind"] == "sie":
            src = Path(sc.get("source", ""))
            if not src.is_file():
                note = f"[MISSING SIE session {src}]"
            plan.append(f"- **{sc['id']}** ({sc['seconds']}s): live SIE session from {src}, revealed step by step")
        else:
            plan.append(f"- **{sc['id']}** ({sc['seconds']}s): title card")
        if note:
            problems.append(f"{sc['id']}: {note}")
        texts = sc["captions"]
        step = sc["seconds"] / len(texts)
        for i, tpl in enumerate(texts):
            text = f"{note} {tpl}" if note else tpl.format_map(_Safe(f or {}))
            cues.append((t + i * step, t + (i + 1) * step, text))
        sie_texts = sc.get("sie_captions") or []
        for i, tpl in enumerate(sie_texts):
            sstep = sc["seconds"] / len(sie_texts)
            text = tpl.format_map(_Safe(f or {}))
            if "[MISSING" in text:
                problems.append(f"{sc['id']}: SIE caption {text!r}")
            sie_cues.append((t + i * sstep, t + (i + 1) * sstep, text))
        t += sc["seconds"]
    if cases < 5:
        problems.append(f"only {cases} of 5 cases are present and meet their expectations")
    if len(kinds) < 3:
        problems.append(f"only {len(kinds)} input formats shown: {sorted(kinds)}")
    if len(langs) < 2:
        problems.append(f"only {len(langs)} languages shown: {sorted(langs)}")
    for tag in BRIEF_TAGS:
        if tag not in tags:
            problems.append(f"no passing scene is tagged '{tag}'")
    (out / "captions.vtt").write_text(
        "WEBVTT\n\n" + "\n".join(f"{_ts(a, '.')} --> {_ts(b, '.')}\n{x}\n" for a, b, x in cues))
    (out / "captions.srt").write_text(
        "\n".join(f"{i}\n{_ts(a, ',')} --> {_ts(b, ',')}\n{x}\n" for i, (a, b, x) in enumerate(cues, 1)))
    (out / "captions-sie.srt").write_text(
        "\n".join(f"{i}\n{_ts(a, ',')} --> {_ts(b, ',')}\n{x}\n" for i, (a, b, x) in enumerate(sie_cues, 1)))
    (out / "plan.md").write_text("\n".join(plan) + "\n")
    (out / "problems.txt").write_text("\n".join(problems) + "\n")
    print(f"{total}s of captions in {out}; formats {sorted(kinds)}, languages {sorted(langs)}; "
          f"problems: {len(problems)}")
    for p in problems:
        print(f"  - {p}")
    return 1 if (problems and strict) else 0
