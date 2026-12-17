"""Every judge card's first move is one complete quote: rate, GST basis and freight, so the agent never has to chase them."""
import json
import re
from pathlib import Path

CARDS = Path(__file__).resolve().parents[2] / "world/sim/judge_personas/cards.json"


def test_each_card_opens_with_a_complete_quote():
    cards = json.loads(CARDS.read_text())
    assert len(cards) == 7
    for c in cards:
        m = c["first_move"]
        assert re.match(r"₹[\d,]+/\w+, GST (\d+% extra|included), freight (included|₹[\d,]+/\w+ extra)$", m), m
        assert c["first_move"] in c["habits"][0]
        assert f"{c['first_quote']:,}" in m


def test_the_freight_the_card_says_is_the_simulators_own():
    """world/runtime.py gives an extra-at-actual tonne supplier 1,000 (steel) or 200 (sand) per tonne; the card must say the same."""
    by = {c["id"]: c["first_move"] for c in json.loads(CARDS.read_text())}
    assert by["J6"].endswith("freight ₹200/t extra")  # S07 sand
    assert by["J7"].endswith("freight ₹1,000/t extra")  # S09 steel
