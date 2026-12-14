"""Agent-side code must never read the simulator's hidden floors and personas."""

import re
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[2] / "src/molbhav"
FORBIDDEN = re.compile(r"world/sim|suppliers_hidden|personas\.json|molbhav\.sim|from molbhav import sim")


def test_agent_side_never_touches_hidden_sim_data():
    bad = []
    for pkg in ("agent", "negotiate", "ledger", "policy", "store"):
        for f in (SRC / pkg).rglob("*.py"):
            if FORBIDDEN.search(f.read_text()):
                bad.append(str(f.relative_to(SRC)))
    assert not bad, f"reads simulator internals: {bad}"


@pytest.mark.parametrize("world", ["base", "wide"])
def test_load_scenario_exposes_no_floor_or_persona(world, monkeypatch):
    """The buyer-visible scenario carries no supplier floor, persona or opening, in the base world and in the wide one (judges and
    hold-out 2 use the wide one). Hidden words are matched as JSON keys or exact persona names, floors as numbers: a SKU TILE-CER-FLOOR-300X300 or a name 'floor tile' is not a leak."""
    import json
    from dataclasses import asdict, is_dataclass

    from molbhav.world.runtime import load_scenario

    if world == "wide":
        monkeypatch.setenv("MOLBHAV_WORLD", "wide")
    else:
        monkeypatch.delenv("MOLBHAV_WORLD", raising=False)
    root = SRC.parents[1] / "world/sim"
    hidden = json.loads((root / ("wide_hidden.json" if world == "wide" else "suppliers_hidden.json")).read_text())
    if world == "wide":  # {"new_suppliers": {...}, "old_suppliers": {...}}
        hidden = {sid: h for group in hidden.values() for sid, h in group.items()}
    floors = {f"{q['floor']:g}" for h in hidden.values() for q in {**h.get("skus", {}), **h.get("extra_skus", {})}.values()}
    assert floors
    personas = {str(h["persona"]).lower() for h in hidden.values() if h.get("persona")}
    word = re.compile(r"(?<![\w-])(floor|persona|opening|market_mid)(?![\w-])", re.IGNORECASE)

    def conv(o):
        return asdict(o) if is_dataclass(o) else str(o)

    def leaks(o):  # a hidden JSON key, or a string that is exactly a hidden persona name
        if isinstance(o, dict):
            for k, v in o.items():
                if word.fullmatch(str(k)):
                    yield f"key {k}"
                yield from leaks(v)
        elif isinstance(o, list | tuple):
            for v in o:
                yield from leaks(v)
        elif isinstance(o, str) and o.strip().lower() in personas:
            yield f"persona {o}"

    for sc in ("demo1-hinglish-tmt-counter", "demo4-stranger-full-advance", "demo5-manipulation"):
        s = load_scenario(sc)
        visible = {k: v for k, v in s.items() if k != "sims"}
        data = json.loads(json.dumps(visible, default=conv, ensure_ascii=False))
        bad = list(leaks(data))
        assert not bad, f"{world}/{sc}: {bad[:3]}"
        # a floor leaks as a NUMBER in a supplier's record or the requirement; catalogue names/aliases (600x600, "OPC 53"), GSTINs and
        # the owner's own limits legitimately contain the same digits
        def numbers(o, key=""):
            if isinstance(o, dict):
                for k, v in o.items():
                    yield from numbers(v, str(k))
            elif isinstance(o, list | tuple):
                for v in o:
                    yield from numbers(v, key)
            elif isinstance(o, int | float) and not isinstance(o, bool) and key not in ("past_orders", "on_time_rate", "qty"):
                yield key, f"{o:g}"

        hit = [(k, v) for k, v in numbers({"suppliers": data.get("suppliers"), "requirement": data.get("requirement")}) if v in floors]
        assert not hit, f"{world}/{sc}: a supplier floor appears as a number: {hit[:3]}"
