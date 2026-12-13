"""FW24: blind, rubric-based read of outgoing message quality, all-SIE runs against frontier runs.

Collects every sent agent message from the judge-sim runs of two arms, grades each one with
claude-haiku-5-5 (spend through molbhav.eval.spend) on a fixed 1-5 rubric, writes a report.
  uv run python -m molbhav.world.msg_quality --out world/cache/msg-quality
"""
from __future__ import annotations

import argparse
import json
import random
import sqlite3
import statistics as st
from collections import defaultdict
from pathlib import Path

from molbhav.world.judge_driver import _ask_model

ROOT = Path(__file__).resolve().parents[3]
CACHE = ROOT / "world/cache"
ARMS = {"all-sie": ["judge-sim-3-allsie", "judge-sim-3-allsie-J5", "judge-sim-3-allsie-J6"],
        "frontier": ["judge-sim-1", "judge-sim-2-j5"]}
CRIT = ["language", "register", "clarity", "human"]
RUBRIC = (
    "You grade one WhatsApp message that a buying agent sent to a supplier in India. Score 1-5 (5 best), "
    "blind to how the message was written:\n"
    "language: written in the language and script the supplier uses (Hindi in Devanagari, Marathi in "
    "Devanagari, Hinglish in Latin letters, English), correct and natural; stray words from another language "
    "or the wrong script lose points.\n"
    "register: politeness and tone fit a small-business buyer talking to a trader (respectful, not stiff, not "
    "pushy, not robotic), and fit the supplier's own style.\n"
    "clarity: the rate, unit, GST basis, freight, quantity and dates it states are unambiguous and complete for "
    "its purpose; a supplier could act on it without asking back.\n"
    "human: sounds like a real person typing on WhatsApp, short, no template stiffness or filler.\n"
    'Reply with ONE JSON object only: {"language":n,"register":n,"clarity":n,"human":n,"note":"<=12 words"}')


def collect() -> list[dict]:
    out = []
    for arm, dirs in ARMS.items():
        for d in dirs:
            base = CACHE / d
            persona = {}
            for sj in base.glob("session-*.json"):
                j = json.loads(sj.read_text())
                persona[j["run_id"]] = j["persona"]
            for db in sorted((base / "live").glob("*/run.db")):
                rid = db.parent.name
                c = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
                nth: dict[tuple, int] = defaultdict(int)
                for tid, body in c.execute("select thread_id, body from outbound where status='sent' order by rowid"):
                    b = json.loads(body)
                    key = (tid, b.get("purpose"))
                    nth[key] += 1
                    prev = c.execute("select body from messages where thread_id=? and direction='in' order by id desc limit 1",
                                     (tid,)).fetchone()
                    try:
                        sup = (json.loads(prev[0]).get("text") or "")[:300] if prev else ""
                    except ValueError:
                        sup = ""
                    out.append({"arm": arm, "run": rid, "persona": persona.get(rid, "?"), "supplier": b.get("supplier_id"),
                                "lang": b.get("lang"), "purpose": b.get("purpose"), "n": nth[key],
                                "text": b.get("text", ""), "supplier_last": sup})
                c.close()
    return out


def grade(m: dict, run_id: str) -> dict | None:
    user = (f"Supplier language: {m['lang']}. Message purpose: {m['purpose']}.\n"
            f"Supplier's latest message to us (may be empty): {m['supplier_last']}\n\nMESSAGE TO GRADE:\n{m['text']}")
    raw = _ask_model(RUBRIC, user, run_id)
    try:
        j = json.loads(raw[raw.index("{"):raw.rindex("}") + 1])
        return {k: int(j[k]) for k in CRIT} | {"note": str(j.get("note", ""))[:80]}
    except (ValueError, KeyError):
        return None


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--out", default="world/cache/msg-quality")
    p.add_argument("--max-per-arm", type=int, default=140)
    a = p.parse_args()
    out = ROOT / a.out
    out.mkdir(parents=True, exist_ok=True)
    msgs = collect()
    rnd = random.Random(24)
    sel = []
    for arm in ARMS:  # same sample size per arm, same purposes mix by random draw
        pool = [m for m in msgs if m["arm"] == arm and m["text"].strip()]
        rnd.shuffle(pool)
        sel += pool[:a.max_per_arm]
    rnd.shuffle(sel)  # grading order carries no arm information
    for m in sel:
        g = grade(m, "world-fw24")
        m["grade"] = g
    (out / "graded.json").write_text(json.dumps(sel, ensure_ascii=False, indent=1))
    ok = [m for m in sel if m["grade"]]
    lines = ["# FW24: outgoing message quality, all-SIE vs frontier (Haiku grader, blind, 1-5)", "",
             f"{len(ok)} graded messages ({len(sel) - len(ok)} grader failures). Rubric: `src/molbhav/world/msg_quality.py`.", "",
             "| arm | n | " + " | ".join(CRIT) + " | mean |", "|---|---|" + "---|" * (len(CRIT) + 1)]
    for arm in ARMS:
        r = [m["grade"] for m in ok if m["arm"] == arm]
        if r:
            means = [st.mean(x[k] for x in r) for k in CRIT]
            lines.append(f"| {arm} | {len(r)} | " + " | ".join(f"{x:.2f}" for x in means) + f" | {st.mean(means):.2f} |")
    lines += ["", "By language (mean of four criteria):", "", "| lang | " + " | ".join(ARMS) + " |", "|---|" + "---|" * len(ARMS)]
    for lang in sorted({m["lang"] for m in ok}):
        row = []
        for arm in ARMS:
            r = [st.mean(m["grade"][k] for k in CRIT) for m in ok if m["arm"] == arm and m["lang"] == lang]
            row.append(f"{st.mean(r):.2f} (n={len(r)})" if r else "-")
        lines.append(f"| {lang} | " + " | ".join(row) + " |")
    lines += ["", "By purpose:", "", "| purpose | " + " | ".join(ARMS) + " |", "|---|" + "---|" * len(ARMS)]
    for pu in sorted({m["purpose"] or "?" for m in ok}):
        row = []
        for arm in ARMS:
            r = [st.mean(m["grade"][k] for k in CRIT) for m in ok if m["arm"] == arm and (m["purpose"] or "?") == pu]
            row.append(f"{st.mean(r):.2f} (n={len(r)})" if r else "-")
        lines.append(f"| {pu} | " + " | ".join(row) + " |")
    lines += ["", "## Example pairs (same persona, purpose and language; one per pair of arms)", ""]
    idx = defaultdict(lambda: defaultdict(list))
    for m in ok:
        idx[(m["persona"], m["purpose"], m["lang"])][m["arm"]].append(m)
    shown = 0
    for key, v in sorted(idx.items(), key=lambda kv: (kv[0][1] == "enquiry", str(kv[0]))):
        if v.get("all-sie") and v.get("frontier") and key[1] != "enquiry" and shown < 5:
            x, y = v["all-sie"][0], v["frontier"][0]
            sc = lambda m: f"{st.mean(m['grade'][k] for k in CRIT):.1f}"
            lines += [f"### {key[0]} / {key[1]} / {key[2]}", f"- all-SIE ({sc(x)}): {x['text']}", f"- frontier ({sc(y)}): {y['text']}", ""]
            shown += 1
    (out / "REPORT.md").write_text("\n".join(lines))
    print("\n".join(lines[:22]))


if __name__ == "__main__":
    main()
