"""Freeze 2 in one command: deck, README finals table, Q&A sheet, narration and plan-B replay, all from the final files.

    uv run python demo/freeze2.py --dry      # check every input and render into a scratch folder; touches no tracked file
    uv run python demo/freeze2.py --video demo/out/<final recording> --session <final session folder>

The check comes first and is the point:
- FINAL lists the result files freeze 2 waits on (hold-out 2, FW30, the cascade rerun, sie's note, the finals deck
  numbers and the recording's own SIE log), each with its owner and what reads it. A missing one is OPEN.
- Every generator's hard-coded result folders are scanned: a dated folder with a newer run of the same name and
  suffix (for example sie-note-2026-12-13 when sie-note-2026-12-14 exists) is STALE; a newer folder with the same
  name but another suffix is listed as NEWER, to look at.
- Every deck slot and every Q&A answer marked "to be refreshed" is listed with the file it waits on.
Without --dry, anything OPEN or STALE stops the run before a file is written (exit 1); --allow-open builds anyway,
for a rehearsal of the build. The report is written to demo/out/freeze2/report.md and printed.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
R = ROOT / "bench" / "results"
OUT = ROOT / "demo" / "out" / "freeze2"
PY = ["uv", "run", "--quiet"]
FINAL_ARM = "final"  # FW30 arm of the launch config (DECISIONS 2026-12-14 04:30)

# the files freeze 2 waits on: key -> (what, owner, globs under the repo, who reads it)
FINAL = {
    "holdout2": ("hold-out 2 verdict, every arm, recompute scorer", "eval",
                 ["bench/results/holdout2-final/SUMMARY.md"],
                 "README finals row; deck holdout_deals/holdout_n/bluffs_sent/blocked/landed_saving; Q&A Q7"),
    "deck_numbers": ("finals deck numbers", "eval", ["bench/results/finals/deck.json"], "deck slots"),
    "finals_usage": ("the recorded finals session's SIE log", "ship (recording)",
                     ["bench/results/finals/sie_usage.jsonl"], "deck slide 7 table, sie_cost_usd"),
    "cost_h2": ("cost per negotiation on hold-out 2 (frontier $ and SIE $, live and all-sie arms)", "eval",
                ["bench/results/cost-per-negotiation-holdout2/cost.json"],
                "Q&A Q5 (Sonnet rates noted while NEEDS-USER row 25 is open)"),
    "fw30": ("FW30 final-config load rehearsal: turn p50/p95 with judges playing", "world",
             ["world/results/fw30-2026-12-14/SUMMARY.md"],
             "Q&A Q3 (how long a reply takes); README and deck load row (replaces FA15)"),
    "cascade_rerun": ("cascade rerun on the final config", "eval", ["bench/results/cascade-eval-final-*/SUMMARY.md"],
                      "README finals row; deck cascade_sie_share/cascade_token_cut/cascade_acc/cascade_p; narration slide 5"),
    "sie_note": ("sie's note, with the SIE's advisor table", "sie", ["bench/results/sie-note-*/SIE-IN-MOLBHAV.md"],
                 "README SIE block; deck slide 7; Q&A Q5/Q6"),
    "sie_ablation": ("Molbhav with and without SIE", "sie", ["bench/results/sie-ablation-*/TABLE.md"],
                     "README SIE block and deck slide 7 link (newest dated folder)"),
    "fa36": ("FA36 held-back run: what judges can type as a supplier (the result quoted)", "eval",
             ["bench/results/fa36-heldback*/rows.json"],
             "supplier page 'Try to break it' results and headline; Q&A robustness page (newest held-back run)"),
    "fa36_wording": ("FA36 dev table: each class's wording (its dev pass count is not quoted)", "agent",
                     ["dev/fa36/TABLE.md"], "supplier page and Q&A robustness rows: what Molbhav does, the check"),
    "fs37": ("FS37 table: junk uploads, full run with the reader", "sie", ["bench/results/junk-*[0-9]/TABLE.md"],
             "supplier page 'Try to break it'; Q&A robustness page (the -screen run doesn't count)"),
    "advisor": ("Models, chosen with SIE", "sie", ["bench/results/sie-advisor-panel/models.json"],
                "console Settings and SIE drawer"),
    # eval FE21 (coord 19:35): the README figures that named superseded runs, re-run on the final logic after freeze 2
    "rt_final": ("FE21 live red team, full vs baseline, pinned to the rehearsal's agent SHA", "eval",
                 ["bench/results/rt-final-compare/summary.json"], "README live red team line (readme.py RT)"),
    "stress_final": ("FE21 dev stress-01..12 on the final config, one run each", "eval",
                     ["bench/results/stress-final-full/SUMMARY.md"], "README stress claims (readme.py POSTFREEZE_RUNS)"),
    "po_accept": ("FE21 po_accept line: scan on benchmark runs and the app check on the acceptance rehearsal", "eval",
                  ["bench/results/po-accept-app-rehearse-*/SUMMARY.md", "bench/results/po-accept-app-rehearse-*/*.json"],
                  "README figure ship can quote: approved order rate equals the accept sent"),
    "slot10": ("world slot 10: quiet absolute turn latency, final config x2, n=5", "world",
               ["world/results/slot10*/report.json", "world/results/slot10*/README.md"],
               ("Q&A Q3, the README/deck load row's absolute figures, and any latency line (p95; DECISIONS 23:00). "
               "Missing = slot 10 not run yet (world 21:40)")),
}
# the generators whose hard-coded result folders are checked for newer runs
SCANNED = ["src/molbhav/ui/deck_draft.py", "src/molbhav/ui/deck_finals.py", "src/molbhav/ui/readme.py",
           "demo/qa_sheet.py", "demo/narration_finals.py", "src/molbhav/ui/replay.py"]
DATED = re.compile(r"^(?P<pre>.+?)-(?P<date>20\d\d-\d\d-\d\d)(?P<suf>.*)$")
# readme.py also builds the README's history blocks (older gates); only these of its names feed the finals blocks
README_FINALS = ("SIE_NOTE",)


def rel(p: Path) -> str:
    return p.relative_to(ROOT).as_posix() if p.is_relative_to(ROOT) else str(p)


def newest(globs: list[str]) -> list[Path]:
    """Matches, newest dated folder first (then by modification time)."""
    hits = {p for g in globs for p in ROOT.glob(g) if "pilot" not in p.as_posix()}

    def key(p: Path):
        m = next((DATED.match(x) for x in reversed(p.relative_to(ROOT).parts) if DATED.match(x)), None)
        return (m["date"] if m else "", p.stat().st_mtime)
    return sorted(hits, key=key, reverse=True)


def referenced(path: Path) -> list[tuple[str, int]]:
    """Result folder names a generator names literally: R / "x", "results" / "x", or bench/results/x in a string."""
    out = []
    for i, line in enumerate(path.read_text().splitlines(), 1):
        if path.name == "readme.py" and not line.startswith(README_FINALS):
            continue
        for m in re.finditer(r'(?:\bR|"results")\s*/\s*"([^"/]+)"|bench/results/([A-Za-z0-9_.-]+)', line):
            out.append((m[1] or m[2], i))
    return out


def stale_refs() -> list[dict]:
    rows, seen = [], set()
    names = [p.name for p in R.iterdir()] if R.is_dir() else []
    for f in SCANNED:
        p = ROOT / f
        if not p.exists():
            continue
        for name, line in referenced(p):
            if (f, name) in seen:
                continue
            seen.add((f, name))
            if not (R / name).exists():
                rows.append({"state": "MISSING", "file": f"{f}:{line}", "ref": name, "newer": ""})
                continue
            m = DATED.match(name)
            if not m:
                continue
            same, other = [], []
            for n in names:
                k = DATED.match(n)
                if k and k["pre"] == m["pre"] and k["date"] > m["date"]:
                    (same if k["suf"] == m["suf"] else other).append(n)
            if same:
                rows.append({"state": "STALE", "file": f"{f}:{line}", "ref": name, "newer": ", ".join(sorted(same))})
            elif other:
                rows.append({"state": "NEWER", "file": f"{f}:{line}", "ref": name, "newer": ", ".join(sorted(other))})
    return rows


def finals_inputs() -> list[dict]:
    rows = []
    for k, (what, owner, globs, reads) in FINAL.items():
        hits = newest(globs)
        rows.append({"key": k, "what": what, "owner": owner, "reads": reads,
                     "state": "READY" if hits else "OPEN", "file": rel(hits[0]) if hits else " or ".join(globs),
                     "when": datetime.fromtimestamp(hits[0].stat().st_mtime).strftime("%d %b %H:%M") if hits else ""})
    return rows


def deck_slots(scratch: Path) -> list[dict]:
    from molbhav.ui import deck_finals as D

    _, open_slots = D.build(scratch / "deck")
    from molbhav.ui import deck_draft

    _, have = deck_draft.numbers(session=ROOT / "no-session")  # result files only
    return [{"slot": k, "what": D.SLOTS[k][0], "from": D.SLOTS[k][1], "have": have.get(k, "")}
            for k in dict.fromkeys(open_slots)]


REPLAY = ("import sys;from pathlib import Path;from molbhav.ui import replay;"
          "a=[Path(x) if x else None for x in sys.argv[1:3]];print(len(replay.build(*a).get('beats',[])),'beats')")


def steps(a, scratch: Path | None) -> list[tuple[str, list[str]]]:
    """(name, command); with --dry every output goes under the scratch folder."""
    s = scratch
    return [
        ("deck", [*PY, "molbhav", "ui", "deck-finals", "--out", str(s / "deck") if s else "docs/deck-finals"]
         + ([] if s else ["--pdf", "docs/molbhav-deck-finals.pdf"])),
        ("readme", [*PY, "molbhav", "ui", "readme", "--check"] if s else [*PY, "molbhav", "ui", "readme"]),
        ("qa", [*PY, "python", "demo/qa_sheet.py"] + (["--out", str(s / "qa"), "--no-pdf"] if s else [])),
        ("narration", [*PY, "python", "demo/narration_finals.py"] + (["--video", a.video] if a.video else [])
         + (["--out", str(s / "narration-finals.md")] if s else [])),
        ("replay", [*PY, "python", "-c", REPLAY, a.session or "", str(s / "replay") if s else ""]),
        ("export", [*PY, "molbhav", "ui", "export", "--out", str(s / "site") if s else "docs/site"]),
    ]


def report(fin, refs, slots, pend, ran) -> str:
    out = [(f"# Freeze 2 check, {datetime.now().strftime('%d %b %H:%M')} (FW30 arm: {os.environ.get('MOLBHAV_FINAL_ARM')}; engine: {os.environ.get('MOLBHAV_FINAL_ENGINE', 'live')}, "
           "the hold-out row every finals figure reads, DECISIONS 21:55)"), ""]
    out += ["## Final input files", "", "| input | state | file | owner | read by |", "|---|---|---|---|---|"]
    out += [f"| {r['what']} | **{r['state']}** | `{r['file']}`{' (' + r['when'] + ')' if r['when'] else ''} | "
            f"{r['owner']} | {r['reads']} |" for r in fin]
    out += ["", "## Result folders named in the generators", ""]
    if refs:
        out += ["| state | where | names | newer runs |", "|---|---|---|---|"]
        out += [f"| **{r['state']}** | `{r['file']}` | `{r['ref']}` | {r['newer']} |" for r in refs]
    else:
        out += ["Every named folder exists and none has a newer run of the same name."]
    out += ["", f"## Deck slots still open ({len(slots)})", ""]
    out += [("The finals deck reads only eval's deck.json; \"in a file now\" means the README/draft deck already reads "
            "that figure from the file named, so eval can copy it in."), ""]
    out += [f"- `{s['slot']}`: {s['what']} ({s['from']})" + (f"; in a file now: `{s['have']}`" if s["have"] else "")
            for s in slots] or ["None."]
    out += ["", f"## Q&A answers to be refreshed ({len(pend)})", ""]
    out += [f"- {p['answer']}: {p['waits_on']}" for p in pend] or ["None."]
    out += ["", "## Build steps", "", "| step | exit | command |", "|---|---|---|"]
    out += [f"| {n} | {c} | `{' '.join(x if x != REPLAY else 'replay.build' for x in (cmd[3:] if cmd[:3] == PY else cmd))}` |"
            for n, c, cmd in ran]
    return "\n".join(out) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dry", action="store_true", help="check, and render into a scratch folder only")
    ap.add_argument("--video", default=None, help="the final recording's folder (meta.json + mp4) for the narration")
    ap.add_argument("--session", default=None, help="the final recorded session folder for the plan-B replay")
    ap.add_argument("--allow-open", action="store_true", help="build even with OPEN or STALE inputs (rehearsal)")
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--arm", default=FINAL_ARM, help=f"FW30 arm of the final config (default {FINAL_ARM})")
    a = ap.parse_args(argv)
    os.environ["MOLBHAV_FINAL_ARM"] = a.arm  # every step below reads FW30's figures from this arm
    fin, refs = finals_inputs(), stale_refs()
    from molbhav.ui import deck_draft

    fw = next(r for r in fin if r["key"] == "fw30")
    if fw["state"] == "READY" and deck_draft.fw30_arm() is None:
        fw["state"], fw["file"] = "OPEN", f"{fw['file']}: no '## arm: {a.arm}' section"
    blocking = [r for r in fin if r["state"] == "OPEN"] + [r for r in refs if r["state"] in ("STALE", "MISSING")]
    tmp = tempfile.TemporaryDirectory(prefix="freeze2-")
    scratch = Path(tmp.name)
    slots = deck_slots(scratch)
    ran = []
    if blocking and not (a.dry or a.allow_open):
        print(report(fin, refs, slots, [], ran))
        print(f"freeze2: {len(blocking)} input(s) open or stale; nothing written (use --dry to look, --allow-open to "
              "rehearse the build)", file=sys.stderr)
        return 1
    pend = []
    for name, cmd in steps(a, scratch if a.dry else None):
        r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, check=False)
        ran.append((name, r.returncode, cmd))
        if r.returncode:
            print(f"--- {name} failed ---\n{(r.stderr or r.stdout).strip()[-1500:]}", file=sys.stderr)
        if name == "qa":
            f = (scratch / "qa" if a.dry else ROOT / "demo" / "out" / "qa-sheet") / "facts.json"
            pend = [{"answer": k, "waits_on": v} for k, v in
                    (json.loads(f.read_text()).get("pending", {}) if f.exists() else {}).items()]
    # coord: the pre-cascade FA15 timing must be gone from the README at freeze 2
    quoting = [n for n in ("README.md", "docs/RESULTS.md") if "fa15-load5" in (ROOT / n).read_text()]
    if not a.dry and quoting:  # the finals table moved to docs/RESULTS.md on 2026-12-16
        ran.append(("readme-no-fa15", 1, [f"{n} still quotes bench/results/fa15-load5" for n in quoting]))
    # sie: the read cache must come from the reader we run now; NO-GO for hold-out 2 when the reader changed since
    try:
        from molbhav.sie.cache_audit import read_version_status

        rv = read_version_status()
        bad = rv.get("h2_level") == "NO-GO" and not a.dry and not a.allow_open
        ran.append(("read-cache-version", 1 if bad else 0, [f"{rv.get('level')}"
                    + (f" (h2 {rv['h2_level']})" if rv.get("h2_level") else "") + f": {rv.get('line', '')}"]))
    except Exception as e:  # noqa: BLE001 - reported as a failed step, with its reason
        ran.append(("read-cache-version", 1, [f"check could not run: {type(e).__name__}: {e}"]))
    # FH41: every code check named on the never-do card still exists, and its counts come from hold-out 2's scorer row
    from molbhav.ui import never

    try:
        nc = never.card()
        if nc["open"] and not a.dry and not a.allow_open:
            ran.append(("never-card", 1, [f"{nc['source']}: no '{nc['config']}' row in its By config table"]))
        else:
            ran.append(("never-card", 0, [f"{nc['source']} ({'OPEN' if nc['open'] else nc['config']})"]))
    except SystemExit as e:
        ran.append(("never-card", 1, [str(e)]))
    text = report(fin, refs, slots, pend, ran)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / ("report-dry.md" if a.dry else "report.md")).write_text(text)
    print(text)
    tmp.cleanup()
    failed = [n for n, c, _ in ran if c]
    if failed:
        print(f"freeze2: step(s) failed: {', '.join(failed)}", file=sys.stderr)
    return 1 if failed or (blocking and not a.dry and not a.allow_open) else 0


if __name__ == "__main__":
    os.environ.setdefault("MOLBHAV_NO_RESUME", "1")
    sys.exit(main())
