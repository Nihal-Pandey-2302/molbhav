"""FS23: the reply turn (intent + extract) as two Gemma calls vs one combined call: quality and turn time, solo and 3 at once.
Quality: intent accuracy on world/scenarios/intent-labelled, field and rate accuracy on the labelled dev texts (extract_latency.dataset).
Output: bench/results/turn-latency-<date>-<tag>/results.json. Dev inputs only."""

from __future__ import annotations

import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path


def main(argv: list[str]) -> int:
    os.environ["MOLBHAV_SIE_MODE"] = "live"
    from molbhav.intake import extract_latency as E
    from molbhav.intake.gemma_extract import extract_text
    from molbhav.intake.intent import chat_intent
    from molbhav.intake.turn_combined import read_combined

    tag = argv[argv.index("--tag") + 1] if "--tag" in argv else "run"
    n_ex = int(argv[argv.index("--limit") + 1]) if "--limit" in argv else 40
    rows = E.dataset(n_ex)
    intents = json.loads(Path("world/scenarios/intent-labelled/labels.json").read_text())

    def separate(text: str, neg: bool):
        t = time.time()
        it = chat_intent(text, neg)
        lines, _ = extract_text(text)
        return it, lines, time.time() - t

    def combined(text: str, neg: bool):
        t = time.time()
        it, lines, _ = read_combined(text, neg)
        return it, lines, time.time() - t

    res = {"n_extract_inputs": len(rows), "n_intent": len(intents), "variants": {}}
    for name, fn in (("separate", separate), ("combined", combined)):
        ok = 0
        for r in intents:
            it, _lines, _ = fn(r["text"], r.get("context") == "negotiating")
            ok += it == r["intent"]
        preds, solo = {}, []
        for r in rows:
            it, lines, dt = fn(r["text"], False)
            preds[r["id"]] = lines
            solo.append(dt)
        three = []
        for k in range(0, min(len(rows), 30) - 2, 3):
            with ThreadPoolExecutor(3) as ex:
                three += list(ex.map(lambda r, f=fn: f(r["text"], False)[2], rows[k : k + 3]))
        res["variants"][name] = {"intent_acc": round(ok / len(intents), 3), "extract": E.score(rows, preds), "solo_s": {"p50": E.pct(solo, 0.5), "p95": E.pct(solo, 0.95)}, "three_at_once_s": {"p50": E.pct(three, 0.5), "p95": E.pct(three, 0.95), "n": len(three)}}
        print(name, json.dumps(res["variants"][name]), flush=True)
    d = Path(f"bench/results/turn-latency-{date.today().isoformat()}-{tag}")
    d.mkdir(parents=True, exist_ok=True)
    (d / "results.json").write_text(json.dumps(res, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
