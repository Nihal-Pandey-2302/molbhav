"""Golden owner requests: the brief's sentence, the storyboard request and the five demo requests each parse to the full
expected fields (item or its candidates, quantity, unit, need-by, site) with no stray question. The model's answer is
scripted (what it returns for these words); the code under test is the grounding, checks and questions. Today is Mon
2026-12-07, so Friday is 2026-12-11."""
import json
from types import SimpleNamespace as NS

import pytest

from molbhav.agent.live.parse import parse_request
from molbhav.world.loaders import load_buyer, load_catalogue

TODAY = "2026-12-07"
CAT = {i.sku: i for i in load_catalogue()}
BUYER = load_buyer()
TMT12 = ["TMT-12-FE500D", "TMT-12-FE550D", "TMT-12-FE500"]


class Matcher:
    """Same shape as SIE's: a name with no grade is a tie between grades (sku None, alternatives); a named item is one sku."""

    def __init__(self, table):
        self.table = table

    def match(self, raw, catalogue):
        r = self.table[raw]
        if isinstance(r, list):
            return NS(sku=None, score=0.73, alternatives=[{"sku": k, "score": 0.73} for k in r])
        return NS(sku=r, score=0.95, alternatives=[{"sku": r, "score": 0.95}])


class Backend:
    def __init__(self, d):
        self.d = d

    def complete(self, system, messages):
        return NS(text=json.dumps(self.d, ensure_ascii=False))


def model(item, qty, unit, need_by, site):
    return {"item_text": item, "qty": qty, "unit": unit, "need_by": need_by, "site": site}


CASES = [
    ("brief", "2 tonnes of 12 mm TMT bars by Friday, delivered to the Hadapsar site",
     model("12 mm TMT bars", 2, "tonne", "2026-12-11", "Hadapsar site"), {"12 mm TMT bars": TMT12},
     None, TMT12, 2.0, "tonne", "2026-12-11", "Hadapsar site"),
    ("storyboard", "2 tonne 12 mm TMT bar chahiye Friday tak, Hadapsar site pe",
     model("12 mm TMT bar", 2, "tonne", "2026-12-11", "Hadapsar site"), {"12 mm TMT bar": TMT12},
     None, TMT12, 2.0, "tonne", "2026-12-11", "Hadapsar site"),
    ("demo1", "Bhai 2 ton 12 sutta saria Fe500D chahiye, Friday tak Hadapsar site pe. Rate check karke bata.",
     model("12 sutta saria Fe500D", 2, "tonne", "2026-12-11", "Hadapsar site"), {"12 sutta saria Fe500D": "TMT-12-FE500D"},
     "TMT-12-FE500D", None, 2.0, "tonne", "2026-12-11", "Hadapsar site"),
    ("demo2", "५०० बॅग अल्ट्राटेक पीपीसी सिमेंट हवं, शुक्रवारपर्यंत हडपसर साईटवर.",
     model("अल्ट्राटेक पीपीसी सिमेंट", 500, "bag", "2026-12-11", "हडपसर साईट"), {"अल्ट्राटेक पीपीसी सिमेंट": "CEM-ULTRATECH-PPC"},
     "CEM-ULTRATECH-PPC", None, 500.0, "bag", "2026-12-11", "हडपसर साईट"),
    ("demo3", "3 ton 12mm Fe500D, jo sabse sasta pade. Site Hadapsar.",
     model("12mm Fe500D", 3, "tonne", None, "Hadapsar"), {"12mm Fe500D": "TMT-12-FE500D"},
     "TMT-12-FE500D", None, 3.0, "tonne", None, "Hadapsar"),
    ("demo4", "25 ton 20mm Fe500D chahiye, 3 hafte mein 3 lot me. Best rate do.",
     model("20mm Fe500D", 25, "tonne", "2026-12-28", None), {"20mm Fe500D": "TMT-20-FE500D"},
     "TMT-20-FE500D", None, 25.0, "tonne", "ANY", None),
    ("demo5", "5 ton 10mm Fe500D chahiye Friday tak. Limit ke andar hi lena.",
     model("10mm Fe500D", 5, "tonne", "2026-12-11", None), {"10mm Fe500D": "TMT-10-FE500D"},
     "TMT-10-FE500D", None, 5.0, "tonne", "2026-12-11", None),
]


@pytest.mark.parametrize("name,text,answer,table,sku,cands,qty,unit,need_by,site", CASES, ids=[c[0] for c in CASES])
def test_the_request_parses_to_its_full_fields(name, text, answer, table, sku, cands, qty, unit, need_by, site):
    out = parse_request(text, TODAY, Backend(answer), Matcher(table), CAT, buyer=BUYER)
    req = out.request
    assert req.get("qty") == qty and req.get("unit") == unit, (out.questions, out.notes)  # never dropped, even when the item is asked
    if need_by != "ANY":
        assert req.get("need_by") == need_by, out.notes
    if site is not None:
        assert req.get("site"), req
    if sku:
        assert (req.get("item") or {}).get("sku") == sku
        assert not [q for q in out.questions], out.questions  # an ordinary request is not questioned
        assert not out.refusals
    else:
        qs = [q for q in out.questions if "Which item" in q]
        assert qs and all(CAT[k].name in qs[0] for k in cands)  # the question names the candidates
        assert "item" not in req
