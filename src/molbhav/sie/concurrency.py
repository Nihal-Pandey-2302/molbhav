"""FS13: how SIE behaves with 1, 3 and 5 live sessions at once (the five judges).

Each session is a thread running N supplier text turns back to back (worst case, no think time). A turn is
what the live worker does on SIE: intent (Gemma, Serverless chat), outgoing guard (Gemma), an embedding query
(bge-m3, Serverless), an extraction call (gliner2, Serverless) and one rerank (bge-reranker-v2-m3: the local
container if loaded, else the Serverless stand-in). Reports per-call latency p50/p90/max for each step and
session count, the lock wait the usage lines recorded, Serverless HTTP status counts (503/429 retries) and how
many calls failed or fell back. Runs in live mode (MOLBHAV_SIE_MODE=live); the container is not touched.
Writes bench/results/sie-concurrency-<date>/{results.json,SUMMARY.md}.
Run: SIE_STOP_USD=10 uv run python -m molbhav.sie.concurrency [--turns 8] [--sessions 1,3,5]
"""

from __future__ import annotations

import json
import os
import sys
import threading
import time
from collections import defaultdict
from datetime import date
from pathlib import Path

OUT = Path(f"bench/results/sie-concurrency-{date.today().isoformat()}")
REPLIES = [
    ("Bhaiya 12mm TMT ka rate 55,800 per tonne + GST, delivery free.", True),
    ("55,000 mein de dunga, kal tak confirm kar do.", True),
    ("रेट 62 रुपये किलो आहे, GST वेगळा.", False),
    ("Sir, quote is valid till Friday. Freight extra at actual.", False),
]
OUTGOING = "Thank you. We can do Rs 54,500 per tonne if you confirm today; another supplier quoted Rs 54,800."


def pct(v: list[float], p: float) -> float:
    v = sorted(v)
    return round(v[min(len(v) - 1, int(p * len(v)))], 3) if v else 0.0


def turn(i: int, rec: list, errs: list) -> None:
    from molbhav.intake.intent import classify_intent
    from molbhav.sie import Sie
    from molbhav.sie.guard import guard

    s = Sie(timeout_s=120)
    text, neg = REPLIES[i % len(REPLIES)]
    steps = [
        ("intent", lambda: classify_intent(text, s, negotiating=neg)),
        ("guard", lambda: guard(OUTGOING, "en", s)),
        ("embed", lambda: s.encode("BAAI/bge-m3", ["12 mm TMT bar Fe500D"], output_types=["dense"], is_query=True)),
        ("extract", lambda: s.extract("fastino/gliner2-large-v1", text, labels=["price", "quantity", "unit"])),
        ("rerank", lambda: s.score("BAAI/bge-reranker-v2-m3", "12 mm TMT", ["TMT bar 12 mm Fe500D", "TMT bar 10 mm Fe500D", "Cement PPC 50 kg"])),
    ]  # fmt: skip
    for name, fn in steps:
        t = time.time()
        try:
            fn()
        except Exception as e:  # noqa: BLE001 - a failed call is a result
            errs.append((name, type(e).__name__))
        rec.append((name, time.time() - t))


def run(n_sessions: int, turns: int) -> dict:
    from molbhav.sie import llm

    llm.STATS.clear()
    rec: list = []
    errs: list = []
    t0 = time.time()
    ths = [
        threading.Thread(target=lambda: [turn(i, rec, errs) for i in range(turns)])
        for _ in range(n_sessions)
    ]
    [t.start() for t in ths]
    [t.join() for t in ths]
    by = defaultdict(list)
    for name, dt in rec:
        by[name].append(dt)
    return {"sessions": n_sessions, "turns_each": turns, "wall_s": round(time.time() - t0, 1), "errors": len(errs),
            "error_kinds": dict(__import__("collections").Counter(f"{a}:{b}" for a, b in errs)),
            "http": dict(llm.STATS),
            "steps": {k: {"n": len(v), "p50": pct(v, 0.5), "p90": pct(v, 0.9), "max": round(max(v), 2)} for k, v in by.items()},
            "turn_s_p50": pct([sum(x for n, x in rec[i : i + 5]) for i in range(0, len(rec), 5)], 0.5),
            "turn_s_p90": pct([sum(x for n, x in rec[i : i + 5]) for i in range(0, len(rec), 5)], 0.9)}  # fmt: skip


def main(argv: list[str]) -> None:
    os.environ.setdefault("MOLBHAV_SIE_MODE", "live")
    os.environ.setdefault("MOLBHAV_INTENT_MODEL", "serverless-chat")
    os.environ.setdefault("MOLBHAV_GUARD_MODEL", "serverless-chat")
    turns = int(argv[argv.index("--turns") + 1]) if "--turns" in argv else 8
    ns = (
        [int(x) for x in argv[argv.index("--sessions") + 1].split(",")]
        if "--sessions" in argv
        else [1, 3, 5]
    )
    usage = OUT / "usage.jsonl"
    OUT.mkdir(parents=True, exist_ok=True)
    os.environ["SIE_USAGE_PATH"] = str(usage)
    res = [run(n, turns) for n in ns]
    waits = [json.loads(x).get("lock_wait_s") for x in usage.read_text().splitlines() if x.strip()]
    waits = [w for w in waits if w is not None]
    out = {"runs": res, "max_lock_wait_s": max(waits) if waits else None, "local_calls": len(waits)}
    (OUT / "results.json").write_text(json.dumps(out, indent=1))
    L = ["# SIE under 1, 3 and 5 concurrent live sessions", "", f"Live mode, {turns} back-to-back turns per session (worst case). Seconds.", "",
         "| sessions | step | n | p50 | p90 | max |", "|---|---|---|---|---|---|"]  # fmt: skip
    for r in res:
        L += [
            f"| {r['sessions']} | {k} | {v['n']} | {v['p50']} | {v['p90']} | {v['max']} |"
            for k, v in r["steps"].items()
        ]
    L += ["", *[f"- {r['sessions']} sessions: wall {r['wall_s']} s, turn p50/p90 {r['turn_s_p50']}/{r['turn_s_p90']} s, errors {r['errors']} {r['error_kinds']}, HTTP {r['http']}" for r in res],
          f"- max lock wait on local calls: {out['max_lock_wait_s']} s over {out['local_calls']} local calls"]  # fmt: skip
    (OUT / "SUMMARY.md").write_text("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main(sys.argv[1:])
