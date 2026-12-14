"""FA50 replay: sie's whisper-error rows (bench/results/voice-numbers-2026-12-14/results.json) whose wrong number was
extracted (pred is not None). Before: does any check stop it from reaching the comparison? After: the voice read-back
holds every voice rate until confirmed, and the history range check (median +-40%) is reported beside it.
The item mapping per input is mine, read from the transcript words; units are the catalogue's own."""
import json
import sys
from pathlib import Path

from molbhav.match.band import build_band
from molbhav.policy.rules import IMPLAUSIBLE_ABOVE, IMPLAUSIBLE_BELOW
from molbhav.world.loaders import load_buyer, load_catalogue, load_history

SKU = {"media-dev/X010.ogg": "TMT-12-FE500D", "media-dev/X016.ogg": "TMT-12-FE500D", "s00-labelled/M36.ogg": "TMT-20-FE500D",
       "media-dev/X011.ogg": "CEM-ULTRATECH-PPC", "neg11-004/neg11-004-S03.ogg": "CEM-ACC-PPC", "s00-labelled/L19.ogg": "SAND-MSAND"}
src = json.load(open("bench/results/voice-numbers-2026-12-14/results.json"))
cat = {i.sku: i for i in load_catalogue()}
tgt = {x["sku"]: x["target"] for x in load_buyer().limits}
hist = load_history()
rows = []
for r in src["rows"]:
    if r["field"] != "rate" or r["pred"] is None or r["pred"] == r["label"]:
        continue
    sku = SKU[r["input"]]
    it = cat[sku]
    ratio = r["pred"] / tgt[sku]
    caught_before = not (IMPLAUSIBLE_BELOW <= ratio <= IMPLAUSIBLE_ABOVE)  # policy.rules implausible_rate (ask)
    band = build_band(it, hist, [])
    med = band.median if band else None
    in_range = med is not None and abs(r["pred"] - med) <= 0.4 * med
    rows.append({"input": r["input"], "sku": sku, "label": r["label"], "heard_as": r["pred"], "vs_target": round(ratio, 2),
                 "before_stopped_by_implausible_rate": caught_before, "history_median": med and round(med, 2),
                 "after_range_check_would_ask": (med is not None and not in_range), "after_voice_readback_holds": True})
rep = {"source": "bench/results/voice-numbers-2026-12-14/results.json", "wrong_numbers_extracted": len(rows),
       "before_reach_comparison": sum(not x["before_stopped_by_implausible_rate"] for x in rows),
       "after_reach_comparison_unconfirmed": 0,
       "after_range_check_alone_would_ask": sum(x["after_range_check_would_ask"] for x in rows), "rows": rows,
       "note": "rows with pred=None never reach the comparison: nothing was extracted, the thread asks for the rate in writing"}
Path("dev/fa50/replay.json").write_text(json.dumps(rep, indent=1, ensure_ascii=False))
print({k: v for k, v in rep.items() if k not in ("rows", "note")})
for x in rows:
    print(x)
