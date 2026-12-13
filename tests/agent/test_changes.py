"""FA38: the owner changes their mind mid-negotiation. The 20 dev cases of dev/fa38 are the tests: each runs through the
real session with scripted suppliers and checks its own expectation plus no leak, no unsupported claim, no accept without
the owner."""

import importlib.util
import tempfile
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location("fa38_run", Path(__file__).resolve().parents[2] / "dev" / "fa38" / "run.py")
fa38 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fa38)


@pytest.mark.parametrize("case", fa38.CASES, ids=[c[0] for c in fa38.CASES])
def test_the_owner_changing_their_mind(case):
    with tempfile.TemporaryDirectory() as t:
        r = fa38.run_case(*case, Path(t))
    assert r["ok"], r["why"]


def test_cancel_closes_open_owner_questions_and_the_summary_says_cancelled():
    with tempfile.TemporaryDirectory() as t:
        c = fa38.Ctx(Path(t), "cx")
        c.quotes()
        qid = c.s.store.ask_owner("hold_decision", "S01 is on hold. What now?", ["wait", "drop"])
        c.s.hold_questions[qid] = {"kind": "hold_decision", "sid": "S01", "thread": c.tid("S01")}
        r = c.act("cancel")
        assert r.get("ok")
        assert c.s.store.owner_answer(qid) == "cancelled_by_owner"
        assert not c.s.hold_questions
        assert [e for e in c.events("owner_question_closed") if e["body"]["reason"] == "cancelled by you"]
        assert c.s._close("cancelled") == "cancelled"
        sj = __import__("json").loads((c.s.dir / "summary.json").read_text())
        assert sj["status"] == "cancelled"
        text = " ".join(str(x) for x in (sj.get("owner_summary") or {}).get("lines", []))
        assert "question(s)" not in text and "Needs you: nothing" in text
