"""The talk documents' F4 slots: a known key becomes the deck's figure, anything else stays open and is listed."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "demo"))

import fill_f4


def test_known_keys_fill_and_free_text_stays():
    text = "Saved `⟨F4: scale_order_inr⟩` per order, ⟨F4: cost_inr⟩ each; matching ⟨F4: matching before⟩."
    new, done, left = fill_f4.fill(text, {"scale_order_inr": 1740.5, "cost_inr": 0.08})
    assert new == "Saved ₹1,740 per order, ₹0.08 each; matching ⟨F4: matching before⟩."
    assert done == ["scale_order_inr", "cost_inr"] and left == ["matching before"]
