import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_cards_are_built_from_hidden_data_and_protocol_has_no_numbers():
    cards = json.loads((ROOT / "world/sim/people_cards/cards.json").read_text())
    assert {c["card"] for c in cards} == {"A", "B", "C", "D", "E"}
    hidden = json.loads((ROOT / "world/sim/suppliers_hidden.json").read_text())
    for c in cards:
        q = hidden[c["supplier_id"]]["skus"][c["sku"]]
        assert c["never_below"]["rate"] < c["first_quote"]["rate"]
        incl = hidden[c["supplier_id"]]["gst"] == "incl"
        assert (c["never_below"]["rate"] >= q["floor"]) if not incl else c["never_below"]["rate"] > q["floor"]
        assert (ROOT / f"world/sim/people_cards/card-{c['card']}.md").read_text().startswith(f"# Card {c['card']}")
    proto = (ROOT / "world/people/PROTOCOL.md").read_text()
    assert not re.search(r"Rs\s*\d|never below \d|\d{2},\d{3}", proto)  # no price numbers in the public page
