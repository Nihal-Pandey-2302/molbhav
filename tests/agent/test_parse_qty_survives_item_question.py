"""Ship's rehearsal: asking 'Which item do you mean?' must not drop the quantity and unit the owner typed."""
import json
from types import SimpleNamespace as NS

from molbhav.agent.live.parse import parse_request


class Backend:
    def __init__(self, d):
        self.d = d

    def complete(self, system, messages):
        return NS(text=json.dumps(self.d))


class Matcher:
    def match(self, raw, catalogue):
        skus = [k for k in catalogue if k.startswith("TMT-12")][:3]
        return NS(sku=None, score=0.73, alternatives=[{"sku": k, "score": 0.73} for k in skus])


def _cat():
    from molbhav.world.loaders import load_catalogue

    return {i.sku: i for i in load_catalogue()}


def test_quantity_and_unit_survive_the_item_question():
    for text in ("2 tonne 12 mm TMT bar chahiye Friday tak, Hadapsar site pe",
                 "2 tonnes of 12 mm TMT bars by Friday, delivered to the Hadapsar site"):
        b = Backend({"item_text": "12 mm TMT bar", "qty": 2, "unit": "tonne", "need_by": "2026-12-18", "site": "Hadapsar site"})
        out = parse_request(text, "2026-12-14", b, Matcher(), _cat())
        assert any("Which item" in q for q in out.questions)
        assert out.request.get("qty") == 2.0 and out.request.get("unit") == "tonne" and "item" not in out.request
