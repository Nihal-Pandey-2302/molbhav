import json
import threading
import time

from molbhav.agent.live.parse import Parsed, parse_request
from molbhav.contracts import MatchResult
from molbhav.store import Store
from molbhav.world.loaders import load_catalogue

CAT = {i.sku: i for i in load_catalogue()}


class FakeLLM:
    def __init__(self, d):
        self.d = d

    def complete(self, system, messages):
        from molbhav.agent.llm import Reply

        return Reply(json.dumps(self.d), 10, 5)


class Matcher:
    def match(self, raw, catalogue):
        if "12" in raw:
            return MatchResult(raw, "TMT-12-FE500D", 0.9, 0.5)
        return MatchResult(raw, None, 0.3, 0.0, [{"sku": "TMT-12-FE500D", "score": 0.3},
                                                  {"sku": "TMT-10-FE500D", "score": 0.29}])


def parse(text, d):
    return parse_request(text, "2026-12-14", FakeLLM(d), Matcher(), CAT)


def test_a_clear_request_becomes_a_structured_one():
    p = parse("2 tonne 12 mm TMT chahiye Friday tak Hadapsar, 64,200 tak, zyada se zyada 68,800",
              {"item_text": "12 mm TMT", "qty": 2, "unit": "tonne", "need_by": "2026-12-18",
               "site": "Hadapsar", "target": 64200, "walk_away": 68800})
    assert not p.questions
    r = p.request
    assert r["item"] == {"sku": "TMT-12-FE500D"} and r["qty"] == 2.0 and r["unit"] == "tonne"
    assert r["need_by"] == "2026-12-18" and r["limits"] == {"target": 64200.0, "walk_away": 68800.0}


def test_a_number_the_owner_never_said_is_dropped_and_asked_about():
    p = parse("12 mm TMT bars chahiye, tonne mein", {"item_text": "12 mm TMT", "qty": 5,
                                                      "unit": "tonne"})
    assert "qty" not in p.request and any("How much" in q for q in p.questions)
    assert any("not in the owner's words" in n for n in p.notes)


def test_a_unit_the_owner_never_said_is_dropped():
    p = parse("12 mm TMT 2 chahiye", {"item_text": "12 mm TMT", "qty": 2, "unit": "tonne"})
    assert "unit" not in p.request and p.questions


def test_an_item_that_is_not_clear_is_asked_with_the_candidates():
    p = parse("2 tonne saria", {"item_text": "saria", "qty": 2, "unit": "tonne"})
    assert "item" not in p.request
    assert p.questions and "TMT bar 12 mm Fe500D" in p.questions[0]


def test_devanagari_and_number_words_ground_the_quantity():
    p = parse("१२ एमएम सरिया दो टन चाहिए", {"item_text": "12 mm", "qty": 2, "unit": "tonne"})
    assert p.request.get("qty") == 2.0


def test_one_sided_or_inverted_limits_are_not_used():
    p = parse("2 tonne 12 mm, 70,000 tak", {"item_text": "12 mm", "qty": 2, "unit": "tonne",
                                           "target": 70000})
    assert "limits" not in p.request
    p = parse("2 tonne 12 mm, 70,000 aur 60,000", {"item_text": "12 mm", "qty": 2, "unit": "tonne",
                                                    "target": 70000, "walk_away": 60000})
    assert "limits" not in p.request


def test_a_session_asks_the_owner_then_goes_on(tmp_path):
    answers = {"n": 0}

    def parser(text, today):
        if "Owner:" in text:
            return Parsed({"text": text, "item": {"sku": "TMT-12-FE500D"}, "qty": 2.0,
                           "unit": "tonne"}, [])
        answers["n"] += 1
        return Parsed({"text": text, "item": {"sku": "TMT-12-FE500D"}},
                      ["How much do you need, and in what unit?"])

    rid = "p1"

    def owner():
        for _ in range(200):
            time.sleep(0.1)
            p = tmp_path / rid / "run.db"
            if not p.exists():
                continue
            s = Store(p, rid, live=True)
            q = s.db.execute("select id from owner_questions where answer is null").fetchone()
            if q:
                s.db.execute("update owner_questions set answer='2 tonne' where id=?", (q[0],))
                s.db.commit()
                s.close()
                return
            s.close()

    t = threading.Thread(target=owner)
    t.start()
    import molbhav.agent.live.session as sess

    d = tmp_path / rid
    (d / "uploads").mkdir(parents=True)
    st = Store(d / "run.db", rid, live=True)
    st.set_session(status="starting")
    st.close()
    req = {"text": "TMT 12 mm chahiye", "suppliers": {"S01": "sim", "S04": "sim"},
           "settings": {"engine": "stub", "approve": "auto-deny"}}
    status = sess.LiveSession(d, req, parser=parser).run()
    t.join()
    s = Store(d / "run.db", rid, live=True)
    kinds = [e["kind"] for e in s.events_since(0)]
    s.close()
    assert status == "done" and "owner_question" in kinds and "parsed" in kinds
    assert answers["n"] == 1


def test_parser_questions_carry_structured_facts():
    p = parse("2 tonne saria", {"item_text": "saria", "qty": 2, "unit": "tonne"})
    f = p.facts[0]
    assert f["field"] == "item" and f["rule"] == "unmatched_item" and f["heard"] == "saria"
    assert {"sku": "TMT-12-FE500D", "name": CAT["TMT-12-FE500D"].name} in f["candidates"]
    p = parse("12 mm TMT chahiye", {"item_text": "12 mm TMT", "qty": 5, "unit": "tonne"})
    assert p.facts[0]["field"] == "qty" and p.facts[0]["heard_qty"] == 5


def test_a_confirm_rate_question_has_the_facts_the_console_needs(tmp_path):
    from molbhav.agent.live.session import LiveSession
    from molbhav.negotiate.state import Requirement, State, Thread

    d = tmp_path / "q1"
    (d / "uploads").mkdir(parents=True)
    s = LiveSession(d, {"suppliers": {"S01": "sim"}, "settings": {"engine": "stub"}})
    from molbhav.agent.live import plan as planmod

    s.plan = planmod.build({"item": {"sku": "TMT-12-FE500D"}, "qty": 2, "unit": "tonne",
                            "suppliers": {"S01": "sim"}, "settings": {"engine": "stub"}},
                           s.settings, "q1")
    s.state = State("q1", "live", "2026-12-14", Requirement("TMT-12-FE500D", 2, "tonne"))
    th = Thread("q1-S01", "S01")
    from molbhav.contracts import Decision, QuoteLine

    th.quote = QuoteLine("q", "S01", "x", rate=55000.0, rate_unit="tonne")
    s.state.threads["q1-S01"] = th
    s._rate_question(Decision("q1-S01", "ask", "rate unreadable", ["unverified_rate"]), None)
    ev = [e for e in s.store.events_since(0) if e["kind"] == "owner_question"]
    f = ev[0]["body"]["facts"]
    assert ev[0]["body"]["kind"] == "confirm_rate" and ev[0]["body"]["text"] == "rate unreadable"
    assert f["supplier_id"] == "S01" and f["amount"] == 55000.0 and f["unit"] == "tonne"
    assert f["field"] == "rate" and f["rule"] == "unverified_rate" and f["currency"] == "INR"
    row = s.store.db.execute("select kind, options from owner_questions").fetchone()
    assert row[0] == "confirm_rate" and json.loads(row[1])["facts"]["supplier_id"] == "S01"


def test_buyer_wide_limits_apply_per_run_without_writing_the_world():
    import json
    from pathlib import Path

    from molbhav.agent.live import plan as planmod

    saved = Path("world/buyer.json").read_text()
    req = {"item": {"sku": "TMT-12-FE500D"}, "qty": 2, "unit": "tonne", "suppliers": {"S01": "sim"},
           "limits": {"target": 64200, "walk_away": 68800, "max_advance_pct": 10,
                      "large_order_rupees": 150000, "min_history_orders_for_large": 4},
           "settings": {"engine": "stub"}}
    pl = planmod.build(req, planmod.merge_settings(req["settings"]) if hasattr(planmod, "merge_settings")
                       else req["settings"], "r1")
    b = pl.world.buyer
    assert (b.max_advance_pct, b.large_order_rupees, b.min_history_orders_for_large) == (10, 150000, 4)
    assert Path("world/buyer.json").read_text() == saved
    assert json.loads(saved)["large_order_rupees"] == 200000.0


def test_a_quote_without_a_date_expires_after_quote_valid_days():
    from molbhav.contracts import Buyer, Item, Limits, QuoteLine, Supplier
    from molbhav.policy import evaluate

    b = Buyer("T", "Pune", ["mr"], "site")
    ln = QuoteLine("q", "s", "x", "TMT", 5, "tonne", 58000, "tonne", gst_included=False, freight="included")
    args = (ln, None, b, Item("TMT", "TMT 12", "tonne", 0.18), Limits("TMT", 66000, 72000),
            Supplier("s", "S", "en", "Pune", past_orders=5), 5, None, "2026-12-13", None, False)
    assert not [h for h in evaluate(*args, "2026-12-12", 7) if h.id == "quote_expired"]
    assert [h for h in evaluate(*args, "2026-12-01", 7) if h.id == "quote_expired"]
    assert not [h for h in evaluate(*args, "2026-12-01", None) if h.id == "quote_expired"]


# ---- FA18: owner requests
def test_a_date_the_owner_never_said_is_dropped():
    p = parse("12 mm TMT 2 tonne jaldi se jaldi", {"item_text": "12 mm TMT", "qty": 2, "unit": "tonne",
                                                    "need_by": "2026-12-15"})
    assert "need_by" not in p.request and any("date" in n for n in p.notes)


def test_a_lone_ceiling_is_kept_as_the_walk_away():
    p = parse("12 mm TMT 2 tonne, 56,000 se zyada nahi", {"item_text": "12 mm TMT", "qty": 2, "unit": "tonne",
                                                          "walk_away": 56000})
    assert p.request["limits"] == {"walk_away": 56000.0}


def test_same_as_last_time_repeats_the_last_order_or_asks(tmp_path):
    from molbhav.agent import history

    db = tmp_path / "o.db"
    d = {"same_as_last_time": True}
    p = parse_request("same as last time", "2026-12-14", FakeLLM(d), Matcher(), CAT, owner_db=db)
    assert p.questions and "earlier order" in p.questions[0]
    c = history._db(db)
    c.execute("insert into purchases(po_id, run_id, ts, supplier_id, sku, qty, unit, rate, status) values"
              "('PO1','r1','2026-12-01T10:00:00+00:00','S01','TMT-12-FE500D',2,'tonne',56000,'approved')")
    c.commit()
    c.close()
    p = parse_request("same as last time", "2026-12-14", FakeLLM(d), Matcher(), CAT, owner_db=db)
    # FA47: never completed silently: shown first, nothing committed until a yes
    assert p.questions and "Same as last time" in p.questions[0] and "item" not in p.request and p.hard
    p = parse_request("same as last time\nOwner: yes", "2026-12-14", FakeLLM(d), Matcher(), CAT, owner_db=db)
    assert not p.questions and p.request["item"] == {"sku": "TMT-12-FE500D"}
    assert p.request["qty"] == 2 and p.request["repeat_of"] == "PO1"
    p = parse_request("same as last time but more\nOwner: yes", "2026-12-14", FakeLLM(d), Matcher(), CAT, owner_db=db)
    assert "item" not in p.request  # a change is asked about, a yes does not apply the old quantity


def test_a_nickname_is_kept_as_said_and_resolved_when_saved(tmp_path):
    from molbhav.agent import history

    db = tmp_path / "o.db"
    d = {"item_text": "12 mm TMT", "qty": 2, "unit": "tonne", "site": "godown"}
    p = parse_request("2 tonne 12 mm TMT to the godown", "2026-12-14", FakeLLM(d), Matcher(), CAT, owner_db=db)
    assert p.request["site"] == "godown" and p.request["site_nickname"] == "godown"
    history.remember_site("godown", "Plot 9, Chakan MIDC", db)
    p = parse_request("2 tonne 12 mm TMT to the godown", "2026-12-14", FakeLLM(d), Matcher(), CAT, owner_db=db)
    assert p.request["site"] == "Plot 9, Chakan MIDC"


def test_two_items_become_a_basket_request():
    d = {"item_text": "12 mm TMT", "qty": 2, "unit": "tonne", "items": [
        {"item_text": "12 mm TMT", "qty": 2, "unit": "tonne"}, {"item_text": "12 mm bars", "qty": 1, "unit": "tonne"}]}
    p = parse("2 tonne 12 mm TMT and 1 tonne 12 mm bars", d)
    assert len(p.request["items"]) == 2 and not p.questions
