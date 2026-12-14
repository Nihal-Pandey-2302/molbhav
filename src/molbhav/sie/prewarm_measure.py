"""FS50 measurement: first-message latency of a judge session, cold vs pre-warmed. Run only in the booked slot.

One "first message" = the SIE work a supplier's first text reply triggers, in order, timed end to end: guard, intent,
gliner2 extract, item matching for two mentions, Gemma chat. The drafted-accept stage is a real metered wording call; the cold arm defeats the prompt cache with a random first line, the warm arm uses the real prompt after agent's prewarm().
Arms alternate (cold, warm, cold, warm, ...), each after a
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


def first_message(s, matcher, arm: str = "warm") -> dict:
    import uuid

    from molbhav.intake.intent import classify_intent
    from molbhav.sie.guard import guard
    from molbhav.sie.latency import HINGLISH, MENTIONS
    from molbhav.sie.llm import chat_text

    nonce = uuid.uuid4().hex[:6]  # a fresh text per arm: the guard and intent answers are cached by text, so a repeat reads the cache, not the model
    steps: dict = {}

    def t(name, fn):
        a = time.time()
        fn()
        steps[name] = round(time.time() - a, 2)

    t("guard", lambda: guard(f"Namaste, rate 55,800 per ton theek hai, delivery Friday tak? ref {nonce}", "hinglish", s))
    t("intent", lambda: classify_intent(f"{HINGLISH} ref {nonce}", s, negotiating=True))
    t("extract", lambda: s.extract("fastino/gliner2-large-v1", "TMT 12mm 55800 per tonne", labels=["price"]))
    t("match", lambda: [matcher.match(m) for m in MENTIONS])
    t("gemma", lambda: chat_text("Reply with the word ok.", max_tokens=8, deadline_s=30, tag="prewarm-measure"))
    t("draft", lambda: _draft(arm))  # the drafted accept's wording call: cold = a prompt-cache miss, warm = the real prompt
    steps["total"] = round(sum(steps.values()), 2)
    return steps


def _draft(arm: str) -> None:
    """One live wording call. Cold arm: a random line is put FIRST in the system prompt, so no cached prefix can match (a true
    cache miss on a prompt of the same size). Warm arm: the real prompt, which agent's prewarm() has just primed."""
    import uuid

    from molbhav.agent.live import plan as planmod
    from molbhav.agent.live.settings import merge
    from molbhav.negotiate.draft import WORDING_SYSTEM_LIVE

    st = merge({})
    if st.get("engine") == "stub":
        return
    system = WORDING_SYSTEM_LIVE if arm == "warm" else f"[{uuid.uuid4()}]\n" + WORDING_SYSTEM_LIVE
    planmod._backend(st, "prewarm-measure").complete(system, [{"role": "user", "content": "PURPOSE: accept\nLANGUAGE: hinglish\nFIX: none"}])


@booked("FS50 pre-warm measurement (cold vs warm first message)")
def main(argv: list[str]) -> int:
    rounds = int(argv[argv.index("--rounds") + 1]) if "--rounds" in argv else 3
    idle = float(argv[argv.index("--idle") + 1]) if "--idle" in argv else 300.0
    from molbhav.intake.dev_eval import load_catalogue
    from molbhav.match import Matcher
    from molbhav.sie import Sie, prewarm

    global OUT
    if "--tag" in argv:
        OUT = Path(f"{OUT}-{argv[argv.index('--tag') + 1]}")  # keep an earlier run's files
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
                from molbhav.agent.live import prewarm as agent_pw

                agent_pw._done = None  # once per process otherwise: each warm arm must really warm
                a = time.time()
                pre = {"took": prewarm.run(), "wall_s": None}
                pre["wall_s"] = round(time.time() - a, 2)
            mem0 = server_memory()
            msg = first_message(s, matcher, arm)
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
        + f"\n- pre-warm cost (warm arm), wall s: {[(r['prewarm_s'] or {}).get('wall_s') for r in runs if r['arm'] == 'warm']}\n"
        + "\n## Median seconds by stage\n" + "\n".join(
            f"- {k}: cold {statistics.median(r['first_message'][k] for r in runs if r['arm'] == 'cold')}, "
            f"warm {statistics.median(r['first_message'][k] for r in runs if r['arm'] == 'warm')}"
            for k in ("guard", "intent", "extract", "match", "gemma", "draft", "total"))
        + "\n"
        "\nCold = container restarted, no pre-warm; Serverless replicas as cold as the idle gap left them.\n"
        "Source: results.json (written by prewarm_measure.py).\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
