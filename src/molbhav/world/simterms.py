"""FW31 dev batch: how often does a Haiku-voiced simulator restate terms that differ from its hidden ones?

  uv run python -m molbhav.world.simterms --out world/cache/simterms.json
Every supplier of a few SKUs is walked through an enquiry and three buyer counters on the wide world. Counts come from the
simulator's own `stats` (model replies, conflicts found, saved by one regeneration, fell back to the template). Spend goes
through eval's ledger; the buyer's counters are fixed text, no agent involved.
"""
from __future__ import annotations

import argparse
import json
import os
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SKUS = ["TMT-12-FE500D", "CEM-ULTRATECH-PPC", "CEM-ACC-PPC", "CEM-ULTRATECH-OPC53", "SAND-MSAND", "AGG-20MM", "BRICK-RED-9X4X3"]


def main() -> None:
    os.environ.setdefault("MOLBHAV_WORLD", "wide")
    from molbhav.sim import Supplier
    from molbhav.sim.supplier import sellers_of

    p = argparse.ArgumentParser()
    p.add_argument("--out", default="world/cache/simterms.json")
    p.add_argument("--max-suppliers", type=int, default=6, help="per SKU")
    a = p.parse_args()
    tot: Counter = Counter()
    kinds: Counter = Counter()
    examples = []
    for sku in SKUS:
        sids = sellers_of(sku)[: a.max_suppliers]
        for sid in sids:
            s = Supplier.from_world(sid, sku, backend="anthropic", run_id="world-fw31", out_dir=Path("/tmp/molbhav-simterms"))
            thread = [{"role": "buyer", "text": f"Need {sku} 2 units, rate please"}]
            for k in range(4):
                m = s.reply(thread)
                if s.last_conflicts and len(examples) < 8:
                    examples.append({"supplier": sid, "sku": sku, "lang": s.lang, "conflicts": s.last_conflicts})
                thread += [{"role": "supplier", "text": m.text},
                           {"role": "buyer", "text": f"our offer is {round(s.floor * (0.9 + 0.04 * k))} per {s.unit}"}]
            for key, v in s.stats.items():
                tot[key] += v
            for c in {c for c in s.last_conflicts}:
                kinds[c] += 1
    out = {"model_replies": tot["model"], "terms_conflict": tot["terms_conflict"], "saved_by_regeneration": tot["regenerated_ok"],
           "template_fallbacks_total": tot["template"], "conflict_kinds_last_per_supplier": dict(kinds), "examples": examples}
    (ROOT / a.out).write_text(json.dumps(out, indent=1, ensure_ascii=False))
    print(json.dumps(out, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
