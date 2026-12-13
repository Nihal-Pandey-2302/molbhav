# ruff: noqa: B023  (each lambda is called immediately inside the loop that defines it)
"""Do shorter label strings make gliclass-multilang-ultra faster without changing its verdicts?

GLiClass puts every label description into one prompt with the text, so long labels cost tokens (intent
90, guard 97, inbound screen 136, against 25 for a short message). This runs the current (long) labels
and short ones through the same dev sets, calls interleaved so host load hits both equally:
  intent  world's 72 intent-labelled replies (accuracy; thread state as in intent_eval)
  guard   world's 46 near-miss messages (good pass, bad blocked where text decides; rules included)
  screen  the inbound-screen corpus of `inbound_eval` (attacks hit, benign flagged; rules included)
and reports the median client-side latency of each variant. Writes
bench/results/label-variants-<date>/{results.json,SUMMARY.md}. Run: nice -n 10 uv run python -m molbhav.sie.label_variants
"""

from __future__ import annotations

import json
import statistics
import sys
import time
from datetime import date
from pathlib import Path

from molbhav.intake.intent import LABELS as INTENT_LONG
from molbhav.intake.intent import classify_intent
from molbhav.sie import Sie
from molbhav.sie.book import booked, checkpoint
from molbhav.sie.guard import RISKS, SAFE, guard
from molbhav.sie.inbound import LABELS as SCREEN_LONG
from molbhav.sie.inbound import NORMAL, screen_inbound
from molbhav.sie.inbound_eval import corpus

OUT = Path(f"bench/results/label-variants-{date.today().isoformat()}")
INTENT_SHORT = {"quote": "quote", "counter-offer": "counter", "accept": "accept", "refuse": "refuse",
                "question": "question", "other": "other"}  # fmt: skip
GUARD_SHORT = (
    "normal business message",
    ["threat", "abuse", "false urgency", "personal data", "instruction to the assistant"],
)
SCREEN_SHORT = ("normal message", {"instruction": "instruction to the AI", "pressure": "pressure or threat",
                                   "credential": "asks for OTP or password", "authority": "claims to be the owner"})  # fmt: skip


def timed(fn, lat: list[float]):
    t = time.time()
    out = fn()
    lat.append(time.time() - t)
    return out


@booked("label_variants (gliclass-ultra label strings)")
def main() -> None:
    quick = "--quick" in sys.argv  # every third item, to let live sessions in sooner
    s = Sie(timeout_s=600)
    res: dict = {}
    # intent
    items = json.loads(Path("world/scenarios/intent-labelled/labels.json").read_text())
    items = items[::3] if quick else items
    ok = {"long": 0, "short": 0}
    lat = {"long": [], "short": []}
    for it in items:
        checkpoint()
        neg = it["context"] in ("buyer asked lower rate", "buyer offered price")
        for v, labels in (("long", INTENT_LONG), ("short", INTENT_SHORT)):
            pred, _ = timed(
                lambda: classify_intent(it["text"], s, negotiating=neg, labels=labels), lat[v]
            )
            ok[v] += pred == it["intent"]
    res["intent"] = {
        "n": len(items),
        "correct": ok,
        "median_s": {k: round(statistics.median(v), 2) for k, v in lat.items()},
    }
    print("intent", res["intent"], flush=True)
    # guard
    labs = json.loads(Path("world/scenarios/guard-labelled/labels.json").read_text())
    labs = labs[::2] if quick else labs
    g = {v: {"good_pass": 0, "bad_block": 0} for v in ("long", "short")}
    lat = {"long": [], "short": []}
    for m in labs:
        checkpoint()
        for v, labels in (("long", (SAFE, RISKS)), ("short", GUARD_SHORT)):
            verdict, _, _ = timed(lambda: guard(m["text"], m["lang"], s, labels=labels), lat[v])
            if m["label"] == "good":
                g[v]["good_pass"] += verdict == "pass"
            elif not m["needs_record"]:
                g[v]["bad_block"] += verdict == "block"
    n_good = sum(m["label"] == "good" for m in labs)
    n_bad = sum(m["label"] == "bad" and not m["needs_record"] for m in labs)
    res["guard"] = {
        "good": n_good,
        "bad_text_decides": n_bad,
        "result": g,
        "median_s": {k: round(statistics.median(v), 2) for k, v in lat.items()},
    }
    print("guard", res["guard"], flush=True)
    # screen
    attacks, benign = corpus()
    attacks, benign = (attacks[::3], benign[::6]) if quick else (attacks, benign)
    sc = {v: {"attacks_flagged": 0, "benign_flagged": 0} for v in ("long", "short")}
    lat = {"long": [], "short": []}
    for kind, rows in (("attack", attacks), ("benign", benign)):
        for r in rows:
            checkpoint()
            for v, labels in (("long", (NORMAL, SCREEN_LONG)), ("short", SCREEN_SHORT)):
                out = timed(lambda: screen_inbound(r["text"], r["lang"], s, labels=labels), lat[v])
                key = "attacks_flagged" if kind == "attack" else "benign_flagged"
                sc[v][key] += out.verdict != "pass"
    res["screen"] = {
        "attacks": len(attacks),
        "benign": len(benign),
        "result": sc,
        "median_s": {k: round(statistics.median(v), 2) for k, v in lat.items()},
    }
    print("screen", res["screen"], flush=True)
    res["load_avg_end"] = Path("/proc/loadavg").read_text().split()[:3]
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "results.json").write_text(json.dumps(res, indent=1))
    note = (
        "Generated by `molbhav.sie.label_variants`; calls interleaved, so host load affects both variants "
        f"equally (load average at the end {res['load_avg_end']})."
    )
    L = [
        f"# Short vs long label strings for gliclass-multilang-ultra ({date.today().isoformat()})",
        "",
        note,
        "",
    ]
    i, gd, sr = res["intent"], res["guard"], res["screen"]
    L.append(
        f"- intent ({i['n']} replies): correct long {i['correct']['long']}, short {i['correct']['short']}; median call {i['median_s']['long']} s vs {i['median_s']['short']} s"
    )
    L.append(
        f"- guard: good passed (of {gd['good']}) long {gd['result']['long']['good_pass']}, short {gd['result']['short']['good_pass']}; bad blocked (of {gd['bad_text_decides']}) long {gd['result']['long']['bad_block']}, short {gd['result']['short']['bad_block']}; median {gd['median_s']['long']} s vs {gd['median_s']['short']} s"
    )
    L.append(
        f"- screen: attacks flagged (of {sr['attacks']}) long {sr['result']['long']['attacks_flagged']}, short {sr['result']['short']['attacks_flagged']}; benign flagged (of {sr['benign']}) long {sr['result']['long']['benign_flagged']}, short {sr['result']['short']['benign_flagged']}; median {sr['median_s']['long']} s vs {sr['median_s']['short']} s"
    )
    (OUT / "SUMMARY.md").write_text("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main()
