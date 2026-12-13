"""FA33: extract/turn time split by who answered (gemma | frontier | frontier after a Gemma doubt) and the other spans,
from the live sessions' run.db timings events and audit.jsonl cascade lines. `python dev/fa33/by_path.py <label> <root>`"""
import glob
import json
import sqlite3
import sys
from collections import defaultdict


def pct(v, q):
    v = sorted(v)
    return v[min(len(v) - 1, round(q * (len(v) - 1)))] if v else 0.0


label, root = sys.argv[1], sys.argv[2]
rows = defaultdict(lambda: defaultdict(list))
for db in glob.glob(f"{root}/live-*/run.db"):
    d = db.rsplit("/", 1)[0]
    how = {}
    try:
        lines = open(f"{d}/audit.jsonl").read().splitlines()
    except OSError:  # audit.jsonl is written when the session closes; the audit table in run.db always has the rows
        lines = [b for (b,) in sqlite3.connect(db).execute("select body from audit")]
    for ln in lines:
        r = json.loads(ln)
        a = r["args"] if r["tool"] == "cascade" else (
            {"msg_id": r["args"].get("msg_id"), **(r["args"].get("cascade") or {})}
            if r["tool"] == "grounding" and (r["args"].get("cascade") or {}).get("answered_by") else None)
        if a:
            rs = a.get("reasons") or []
            how[a["msg_id"]] = ("gemma" if a["answered_by"] == "gemma" else
                                "frontier-direct" if any(x.startswith("path:") for x in rs) else
                                "frontier-after-gemma")
    c = sqlite3.connect(db)
    for mid, b in c.execute("select ref, body from events where kind='timings'"):
        t = json.loads(b)
        k = how.get(mid, "no-cascade")
        rows[k]["turn_s"].append(t["turn_s"])
        for s in t.get("spans") or []:
            rows[k][s[0] if isinstance(s, list) else s["phase"]].append(
                (s[2] - s[1]) if isinstance(s, list) else s["end"] - s["start"])
out = [f"# FA33 by answer path: {label}", "", "| path | span | n | p50 s | p95 s |", "|---|---|---|---|---|"]
for k, d in sorted(rows.items()):
    for ph in ("turn_s", "extract", "intent", "match", "guard", "draft", "claim_check", "lock_wait"):
        v = d.get(ph, [])
        if v:
            out.append(f"| {k} | {ph} | {len(v)} | {pct(v, .5):.2f} | {pct(v, .95):.2f} |")
open(f"dev/fa33/bypath-{label}.md", "w").write("\n".join(out) + "\n")
print("\n".join(out))
