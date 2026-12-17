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
        assert re.match(r"₹[\d,]+/\w+, GST (\d+% extra|included), freight (included|₹[\d,]+/\w+ extra|₹[\d,]+ for the load, extra)$", m), m
        assert c["first_move"] in c["habits"][0]
        assert f"{c['first_quote']:,}" in m
