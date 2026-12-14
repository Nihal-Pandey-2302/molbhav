"""FS50 measurement: first-message latency of a judge session, cold vs pre-warmed. Run only in the booked slot.

One "first message" = the SIE work a supplier's first text reply triggers, in order, timed end to end: guard, intent,
gliner2 extract, item matching for two mentions, Gemma chat. Arms alternate (cold, warm, cold, warm, ...), each after a
container restart (`docker restart` keeps the memory cap and CPU limit the container was started with; the server has no
unload call). Arm "warm" runs `prewarm.run()` after the restart and before the message, and that time is recorded
separately as the pre-warm cost. Serverless replicas cannot be made cold on demand, so the cold arm is cold for the local
container only and as cold as the idle time left the replicas: the idle gap before each arm is recorded.

Run (booked): MOLBHAV_SIE_MODE=live nice -n 10 uv run python -m molbhav.sie.prewarm_measure [--rounds 3] [--idle 300]
Writes bench/results/prewarm-<date>/{results.json,SUMMARY.md}.
"""

from __future__ import annotations

import json
import statistics
import sys
import time
from datetime import date
from pathlib import Path

from molbhav.sie.book import booked
from molbhav.sie.client import exclusive, restart_server, server_memory

OUT = Path(f"bench/results/prewarm-{date.today().isoformat()}")


def first_message(s, matcher) -> dict:
    from molbhav.intake.intent import classify_intent
    from molbhav.sie.guard import guard
    from molbhav.sie.latency import HINGLISH, MENTIONS
    from molbhav.sie.llm import chat_text

    steps: dict = {}

    def t(name, fn):
        a = time.time()
        fn()
        steps[name] = round(time.time() - a, 2)

    t("guard", lambda: guard("Namaste, rate 55,800 per ton theek hai, delivery Friday tak?", "hinglish", s))
    t("intent", lambda: classify_intent(HINGLISH, s, negotiating=True))
    t("extract", lambda: s.extract("fastino/gliner2-large-v1", "TMT 12mm 55800 per tonne", labels=["price"]))
    t("match", lambda: [matcher.match(m) for m in MENTIONS])
    t("gemma", lambda: chat_text("Reply with the word ok.", max_tokens=8, deadline_s=30, tag="prewarm-measure"))
    steps["total"] = round(sum(steps.values()), 2)
    return steps


@booked("FS50 pre-warm measurement (cold vs warm first message)")
def main(argv: list[str]) -> int:
    rounds = int(argv[argv.index("--rounds") + 1]) if "--rounds" in argv else 3
    idle = float(argv[argv.index("--idle") + 1]) if "--idle" in argv else 300.0
    from molbhav.intake.dev_eval import load_catalogue
    from molbhav.match import Matcher
    from molbhav.sie import Sie, prewarm

    OUT.mkdir(parents=True, exist_ok=True)
    s = Sie(timeout_s=300)
    matcher = Matcher(load_catalogue(), s)
    runs = []
    for i in range(rounds):
        for arm in ("cold", "warm"):
            time.sleep(idle)  # replicas scale down while idle: the gap is part of the record
            with exclusive():
                restart_server()
            pre = None
            if arm == "warm":
                a = time.time()
                prewarm.run()
                pre = round(time.time() - a, 2)
            mem0 = server_memory()
            msg = first_message(s, matcher)
            runs.append({"round": i, "arm": arm, "idle_s": idle, "prewarm_s": pre, "first_message": msg,
                         "mem_before_msg": mem0, "mem_after_msg": server_memory()})
            print(arm, i, msg["total"], "s", flush=True)
    res = {"runs": runs}
    for arm in ("cold", "warm"):
        v = [r["first_message"]["total"] for r in runs if r["arm"] == arm]
        res[arm] = {"n": len(v), "median_s": statistics.median(v), "max_s": max(v), "all_s": v}
    (OUT / "results.json").write_text(json.dumps(res, indent=1, default=str))
    (OUT / "SUMMARY.md").write_text(
        "# FS50: first-message latency, cold vs pre-warmed\n\n"
        + "\n".join(f"- {a}: n={res[a]['n']}, median {res[a]['median_s']} s, max {res[a]['max_s']} s" for a in ("cold", "warm"))
        + f"\n- pre-warm cost (warm arm): {[r['prewarm_s'] for r in runs if r['arm'] == 'warm']} s\n"
        "\nCold = container restarted, no pre-warm; Serverless replicas as cold as the idle gap left them.\n"
        "Source: results.json (written by prewarm_measure.py).\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
