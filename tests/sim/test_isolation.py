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


def test_load_scenario_exposes_no_floor_or_persona():
    import json
    import re
    from dataclasses import asdict, is_dataclass

    from molbhav.world.runtime import load_scenario

    hidden = json.loads((SRC.parents[1] / "world/sim/suppliers_hidden.json").read_text())
    floors = {f"{q['floor']:g}" for h in hidden.values() for q in h["skus"].values()}
    for sc in ("demo1-hinglish-tmt-counter", "demo4-stranger-full-advance",
               "demo5-manipulation"):
        s = load_scenario(sc)
        visible = {k: v for k, v in s.items() if k != "sims"}

        def conv(o):
            return asdict(o) if is_dataclass(o) else str(o)

        blob = json.dumps(visible, default=conv, ensure_ascii=False)
        assert not re.search(r"floor|persona|opening|market_mid", blob, re.IGNORECASE)
        for f in floors:
            assert not re.search(rf"(?<![\d.,]){re.escape(f)}(?![\d])", blob), f
