import json

from molbhav.negotiate.draft import TemplateDrafter
from molbhav.negotiate.run import run_scenario
from molbhav.negotiate.stubs import StubIntake, StubMatcher, stub_world


def _run(tmp_path, **kw):
    world, req, sims = stub_world()
    reg = {}
    for s in sims.values():
        s.registry = reg
    out = tmp_path / "out"
    r = run_scenario("stub", world, req, sims, StubIntake(reg), StubMatcher(), TemplateDrafter(),
                     out, "r1", **kw)
    return r, out, world


def test_end_to_end_ready_for_approval(tmp_path):
    r, out, world = _run(tmp_path)
    assert r.error == "" and r.deal and r.approvals_requested == 1
    po = json.loads((out / "po.json").read_text())
    assert po["status"] == "awaiting_approval" and po["total"] > 0
    lim = world.limits("TMT-12-FE500D")
    assert po["lines"][0]["landed_per_unit"] <= lim.walk_away  # never above walk-away
    assert r.best_first_quote_total and po["lines"][0]["landed_per_unit"] < r.best_first_quote_total


def test_asks_instead_of_guessing_gst(tmp_path):
    r, out, _ = _run(tmp_path)
    assert r.asks >= 1  # the evasive supplier leaves GST/freight unknown
    dec = [json.loads(x) for x in (out / "decisions.jsonl").read_text().splitlines()]
    assert any(d["action"] == "ask" and "unknown_field" in d["rules"] for d in dec)


def test_outputs_and_audit_exist(tmp_path):
    _, out, _ = _run(tmp_path)
    for f in ("run.json", "transcript.jsonl", "audit.jsonl", "po.json"):
        assert (out / f).exists()
    tools = [json.loads(x)["tool"] for x in (out / "audit.jsonl").read_text().splitlines()]
    assert "request_approval" in tools and "decision" in tools


def test_no_money_message_claims_unbacked_numbers(tmp_path):
    _, out, _ = _run(tmp_path)
    tr = [json.loads(x) for x in (out / "transcript.jsonl").read_text().splitlines()]
    for m in (t for t in tr if t["dir"] == "out" and t["purpose"] == "counter"):
        assert any(c["kind"] == "own_offer" for c in m["claims"])


def test_resume_from_store(tmp_path):
    r, out, _ = _run(tmp_path)
    from molbhav.negotiate.state import State
    from molbhav.store import Store

    s = Store(out / "run.db", "r1")
    st = State.from_dict(s.load_state())
    assert st.done and st.po_supplier == r.supplier_id


def test_savings_figures_are_on_the_same_basis(tmp_path):
    """landed_total and best_first_quote_total are both for the whole requirement quantity."""
    r, out, _world = _run(tmp_path)
    tr = [json.loads(x) for x in (out / "transcript.jsonl").read_text().splitlines()]
    first = {}
    for t in tr:
        if t["dir"] == "first_quote":
            first.setdefault(t["supplier_id"], t["landed_per_unit"])
    qty = 2  # stub requirement: 2 tonnes of a per-tonne item
    assert r.best_first_quote_total == round(min(first.values()) * qty, 2)
    po = json.loads((out / "po.json").read_text())
    assert r.landed_total == po["total"] == round(po["lines"][0]["landed_per_unit"] * qty, 2)
    assert r.landed_total < r.best_first_quote_total  # a real saving, not a unit mismatch


def test_run_json_records_the_code_that_produced_it(tmp_path):
    _, out, _ = _run(tmp_path)
    r = json.loads((out / "run.json").read_text())
    assert len(r["code_commit"]) == 40 and isinstance(r["code_dirty"], bool)


def test_best_first_quote_ignores_suppliers_the_rules_held(tmp_path):
    """A stranger's cheap first quote that a rule held is not a price we could have taken."""
    from molbhav.negotiate.state import State
    from molbhav.store import Store

    world, req, sims = stub_world()
    reg = {}
    for s in sims.values():
        s.registry = reg
    world.suppliers["s2"].past_orders = 0  # s2 (cheapest floor) is a stranger on a large order
    world.buyer.large_order_rupees = 1000.0
    out = tmp_path / "o"
    r = run_scenario("stub", world, req, sims, StubIntake(reg), StubMatcher(), TemplateDrafter(),
                     out, "bh")
    st = State.from_dict(Store(out / "run.db", "bh").load_state())
    held = {t.supplier_id for t in st.threads.values() if t.status == "held"}
    assert "s2" in held
    tr = [json.loads(x) for x in (out / "transcript.jsonl").read_text().splitlines()]
    firsts = {t["supplier_id"]: t["landed_per_unit"] for t in tr if t["dir"] == "first_quote"}
    eligible = [v for k, v in firsts.items() if k not in held]
    assert r.best_first_quote_total == round(min(eligible) * 2, 2)
