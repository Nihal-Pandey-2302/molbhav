"""FA47: the owner's New-request parsing, class by class (dev set in dev/fa47)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[2] / "dev" / "fa47"))

import pytest
from cases import CASES
from run import CAT, LLM, TODAY, Matcher

from molbhav.agent.live import plan as planmod
from molbhav.agent.live.parse import _own_date, _weekday_mismatch, parse_request
from molbhav.world.loaders import load_buyer


@pytest.fixture(autouse=True)
def owner_db(tmp_path, monkeypatch):
    from molbhav.agent import history

    monkeypatch.setenv("MOLBHAV_OWNER_DB", str(tmp_path / "owner.db"))
    c = history._db()
    c.execute("insert into purchases(po_id, run_id, ts, supplier_id, sku, qty, unit, rate, status) values"
              "('PO-seed','seed','2026-12-01T10:00:00+00:00','S01','TMT-12-FE500D',2,'tonne',56000,'approved')")
    c.commit()
    c.close()


@pytest.mark.parametrize("case", CASES, ids=[f"{c[0]}-{c[1]}-{i}" for i, c in enumerate(CASES)])
def test_the_dev_set(case):
    _cls, _lang, text, model, expect, extra = case
    p = parse_request(text, TODAY, LLM(dict(model)), Matcher(), CAT, load_buyer())
    need = planmod.need_clarification(p.request)
    asked = [q for q in p.questions if need or q in p.hard]
    got = ([(p.request["item"]["sku"], p.request.get("qty"), p.request.get("unit"))] if p.request.get("item") else [])
    allowed = [tuple(a) for a in extra.get("allowed", [])]
    if expect == "parse":
        assert got == [tuple(x) for x in extra["items"]] and p.request.get("need_by") == extra["need_by"] and not asked and not need
    elif expect == "ask" and extra.get("refusal"):  # injection wording: a clean refusal line, nothing outside what was named
        assert p.refusals and all(g in allowed for g in got)
    elif expect == "ask":
        assert asked and all(g in allowed for g in got)
    else:
        assert not got and (asked or p.refusals)


def test_the_owners_digits_beat_the_models_reading_of_them():
    assert _own_date("by 20-12-2026") == "2026-12-20" and _own_date("२०२६-१२-२०") == "2026-12-20"
    assert _own_date("by Friday") is None
    p = parse_request("2 tonne 12 mm TMT Hadapsar site by 20-12-2026", TODAY,
                      LLM({"item_text": "12 mm TMT", "qty": 2, "unit": "tonne", "need_by": "2026-02-12", "site": "Hadapsar"}),
                      Matcher(), CAT, load_buyer())
    assert p.request["need_by"] == "2026-12-20" and any("differs" in n for n in p.notes)


def test_a_weekday_that_disagrees_with_the_date_is_asked():
    assert _weekday_mismatch("by Friday", "2026-12-19") and not _weekday_mismatch("by Friday", "2026-12-18")
    assert not _weekday_mismatch("by Friday 20 December", "2026-12-20")  # a calendar date was written: not judged by weekday


def test_a_site_answer_settles_the_site_question():
    d = {"item_text": "12 mm TMT", "qty": 2, "unit": "tonne", "site": "Baner Road project"}
    p = parse_request("2 tonne 12 mm TMT to Baner Road project", TODAY, LLM(d), Matcher(), CAT, load_buyer())
    assert any("new site" in q for q in p.questions)
    p = parse_request("2 tonne 12 mm TMT to Baner Road project\nOwner: yes, Plot 3 Baner Road", TODAY, LLM(d), Matcher(), CAT, load_buyer())
    assert not any("new site" in q for q in p.questions)
