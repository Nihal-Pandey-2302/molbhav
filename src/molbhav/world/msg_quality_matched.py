"""FW25: matched re-grade of outgoing message quality, all-SIE against the default (frontier-cascade) engine.

Same scenario for both arms: the finals cast with scripted suppliers (every supplier reply is fixed text, so the two engines see
identical inbound messages and differ only in what the agent writes). Each arm runs --repeat times. Messages are paired by
(supplier, purpose, n-th of that purpose in the thread) and graded blind, in a shuffled order, with the FW24 rubric.

  uv run python -m molbhav.world.msg_quality_matched run --repeat 3      # runs the sessions (books the SIE container)
  uv run python -m molbhav.world.msg_quality_matched grade               # grades them and writes the report
Output: world/cache/msg-quality-matched-<tag>/{runs.json,graded.json,REPORT.md}; --tag before|after
"""
from __future__ import annotations

import argparse
import json
import os
import random
import sqlite3
import statistics as st
import subprocess
import sys
import time
from collections import defaultdict
from pathlib import Path

from molbhav.world.msg_quality import CRIT, grade

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "world/cache/msg-quality-matched"  # main() appends -<tag>
LIVE = Path(os.environ.get("MOLBHAV_LIVE_DIR") or Path.home() / ".cache/molbhav/live")
ARMS = {"all-sie": "all-sie", "default": "real"}


def _wait_done(proc: subprocess.Popen, rid: str, limit_s: float = 1500) -> int:
    """The run ends by itself (auto-deny) or, when an owner question is open, parks at waiting_owner: all messages are written by
    then, so once the status has been waiting_owner with no new message for 25 s the run's process group (ours) is stopped."""
    db = LIVE / rid / "run.db"
    t0, last, since = time.time(), None, None
    while time.time() - t0 < limit_s:
        if proc.poll() is not None:
            return proc.returncode
        try:
            c = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=2)
            row = c.execute("select status, messages from sessions").fetchone()
            c.close()
        except sqlite3.Error:
            row = None
        if row and row[0] == "waiting_owner":
            if row != last:
                last, since = row, time.time()
            elif time.time() - since > 25:
                os.killpg(proc.pid, 15)
                time.sleep(3)
                return -15
        else:
            last = since = None
        time.sleep(3)
    os.killpg(proc.pid, 15)
    return -9


def run_sessions(repeat: int, src: str | None = None) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    base = json.loads((ROOT / "world/cast/finals_request_scripted.json").read_text())
    runs = json.loads((OUT / "runs.json").read_text()) if (OUT / "runs.json").exists() else []
    for i in range(repeat):
        for arm, engine in ARMS.items():  # alternate, so a load spike hits both arms
            rid = f"world-fw25-{arm}-{int(time.time()) % 100000}-{i}"
            req = {**base, "settings": {**base["settings"], "engine": engine, "approve": "auto-deny"}}  # ends the run, no waiting
            rf = OUT / f"{rid}.request.json"
            rf.write_text(json.dumps(req, indent=1))
            cmd = [sys.executable, "-m", "molbhav.sie.book", "run", f"world fw25 {arm}", "--role", "world", "--",
                   "uv", "run", "molbhav", "live", "run", "--request", str(rf), "--run-id", rid]
            env = {**os.environ, "MOLBHAV_CAST": "finals"}
            if src:  # a git worktree of an older commit: its src/ wins over the editable install
                env["PYTHONPATH"] = f"{src}:{env.get('PYTHONPATH', '')}"
            proc = subprocess.Popen(["nice", "-n", "10", *cmd], cwd=ROOT, env=env, start_new_session=True,
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            code = _wait_done(proc, rid)
            runs.append({"run_id": rid, "arm": arm, "engine": engine, "exit": code, "src": src or "tree"})
            (OUT / "runs.json").write_text(json.dumps(runs, indent=1))
            print(rid, arm, "exit", code, flush=True)


def messages(run_id: str, arm: str) -> list[dict]:
    db = LIVE / run_id / "run.db"
    c = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    out, nth = [], defaultdict(int)
    for tid, body in c.execute("select thread_id, body from outbound where status='sent' order by rowid"):
        b = json.loads(body)
        key = (b.get("supplier_id"), b.get("purpose"))
        nth[key] += 1
        prev = c.execute("select body from messages where thread_id=? and direction='in' order by id desc limit 1", (tid,)).fetchone()
        sup = ""
        if prev:
            try:
                sup = (json.loads(prev[0]).get("text") or json.loads(prev[0]).get("raw_text") or "")[:300]
            except ValueError:
                pass
        out.append({"arm": arm, "run": run_id, "supplier": key[0], "purpose": key[1], "n": nth[key], "lang": b.get("lang"),
                    "text": b.get("text", ""), "supplier_last": sup})
    c.close()
    return out


def grade_all() -> None:
    runs = [r for r in json.loads((OUT / "runs.json").read_text()) if (LIVE / r["run_id"] / "run.db").exists()]
    msgs = [m for r in runs for m in messages(r["run_id"], r["arm"]) if m["text"].strip()]
    order = list(range(len(msgs)))
    random.Random(25).shuffle(order)  # grading order carries no arm information
    for i in order:
        msgs[i]["grade"] = grade(msgs[i], "world-fw25")
    (OUT / "graded.json").write_text(json.dumps(msgs, ensure_ascii=False, indent=1))
    ok = [m for m in msgs if m["grade"]]
    lines = ["# FW25: matched message quality, all-SIE vs default engine (finals cast, scripted suppliers, Haiku grader, blind)", "",
             (f"{len(runs)} sessions, {len(ok)} graded messages ({len(msgs) - len(ok)} grader failures). Same scenario and identical "
              "supplier replies in both arms; rubric in `msg_quality.py`."), "",
             "| arm | n | " + " | ".join(CRIT) + " | mean |", "|---|---|" + "---|" * (len(CRIT) + 1)]
    for arm in ARMS:
        r = [m["grade"] for m in ok if m["arm"] == arm]
        if r:
            means = [st.mean(x[k] for x in r) for k in CRIT]
            lines.append(f"| {arm} | {len(r)} | " + " | ".join(f"{x:.2f}" for x in means) + f" | {st.mean(means):.2f} |")
    # paired: same (supplier, purpose, n) in each repetition; compare the per-key mean of each arm
    keys = defaultdict(lambda: defaultdict(list))
    for m in ok:
        keys[(m["supplier"], m["purpose"], m["n"])][m["arm"]].append(st.mean(m["grade"][k] for k in CRIT))
    diffs = [st.mean(v["all-sie"]) - st.mean(v["default"]) for v in keys.values() if v.get("all-sie") and v.get("default")]
    if diffs:
        wins = sum(d > 0.25 for d in diffs)
        losses = sum(d < -0.25 for d in diffs)
        lines += ["", (f"Paired by (supplier, purpose, n-th message): {len(diffs)} pairs; mean difference all-SIE minus default "
                       f"{st.mean(diffs):+.2f}; all-SIE better by over 0.25 in {wins}, worse in {losses}, level in "
                       f"{len(diffs) - wins - losses}."),
                  "", "By purpose (mean of four criteria):", "", "| purpose | all-sie | default |", "|---|---|---|"]
        for pu in sorted({m["purpose"] or "?" for m in ok}):
            row = []
            for arm in ARMS:
                r = [st.mean(m["grade"][k] for k in CRIT) for m in ok if m["arm"] == arm and (m["purpose"] or "?") == pu]
                row.append(f"{st.mean(r):.2f} (n={len(r)})" if r else "-")
            lines.append(f"| {pu} | " + " | ".join(row) + " |")
        lines += ["", "## Example pairs (largest differences, both directions)", ""]
        best = sorted(((st.mean(v["all-sie"]) - st.mean(v["default"]), k) for k, v in keys.items() if v.get("all-sie") and v.get("default")))
        for d, k in best[:2] + best[-3:]:
            a = next(m for m in ok if m["arm"] == "all-sie" and (m["supplier"], m["purpose"], m["n"]) == k)
            b = next(m for m in ok if m["arm"] == "default" and (m["supplier"], m["purpose"], m["n"]) == k)
            lines += [f"### {k[0]} / {k[1]} #{k[2]} (difference {d:+.2f})", f"- all-SIE: {a['text']}", f"- default: {b['text']}", ""]
    (OUT / "REPORT.md").write_text("\n".join(lines))
    print("\n".join(lines[:22]))


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("cmd", choices=["run", "grade"])
    p.add_argument("--repeat", type=int, default=3)
    p.add_argument("--src", help="path of a git worktree to run the agent code from (PYTHONPATH=<src>/src)")
    p.add_argument("--tag", default="before", help="before | after: the output folder is msg-quality-matched-<tag>")
    a = p.parse_args()
    global OUT
    OUT = ROOT / f"world/cache/msg-quality-matched-{a.tag}"
    run_sessions(a.repeat, (a.src + '/src') if a.src else None) if a.cmd == "run" else grade_all()


if __name__ == "__main__":
    main()
