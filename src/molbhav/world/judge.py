"""Judge personas (FW14): playable supplier cards for judges, and the matching simulators.

    from molbhav.world.judge import cards, sim_cast

    cards()                    # the seven cards (six honest suppliers + one tricky), for the supplier page
    sim_cast("J3")             # {"sku", "supplier_id", "cast"}: live_sims(sku, supplier_ids=[sid], cast=cast)

Numbers (first quote, floor, terms) come from the simulator's hidden data via build_judge.py, never typed by
hand. The cards go to the HUMAN who plays that supplier; agent code must never read them (they live under
world/sim/judge_personas/, which the isolation test guards).
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DIR = ROOT / "world/sim/judge_personas"


def cards() -> list[dict]:
    return json.loads((DIR / "cards.json").read_text())


def card(pid: str) -> dict:
    return next(c for c in cards() if c["id"] == pid)


def sim_cast(pid: str) -> dict:
    """The simulator that plays this persona: pass `cast` and supplier_ids=[supplier_id] to live_sims."""
    c = card(pid)
    return {"sku": c["sku"], "supplier_id": c["supplier_id"],
            "cast": {"sku": c["sku"], "members": {c["supplier_id"]: {"set": c["sim"]["set"]}}}}
