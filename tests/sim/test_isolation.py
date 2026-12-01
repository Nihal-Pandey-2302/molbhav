"""Agent-side code must never read the simulator's hidden floors and personas."""

import re
from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "src/molbhav"
FORBIDDEN = re.compile(r"world/sim|suppliers_hidden|personas\.json|molbhav\.sim|from molbhav import sim")


def test_agent_side_never_touches_hidden_sim_data():
    bad = []
    for pkg in ("agent", "negotiate", "ledger", "policy", "store"):
        for f in (SRC / pkg).rglob("*.py"):
            if FORBIDDEN.search(f.read_text()):
                bad.append(str(f.relative_to(SRC)))
    assert not bad, f"reads simulator internals: {bad}"
