import json

from molbhav.negotiate.draft import TemplateDrafter
from molbhav.negotiate.run import run_scenario
from molbhav.negotiate.stubs import StubIntake, StubMatcher, stub_world
from molbhav.store import Store


def _run(tmp_path, approve="auto-deny", guard=None, pre=None, store=None, timeout=1):
    world, req, sims = stub_world()
    reg = {}
    for s in sims.values():
        s.registry = reg
    out = tmp_path / "o"
    st = store or Store(out / "run.db", "g")
    if pre:
        pre(st)
    r = run_scenario("stub", world, req, sims, StubIntake(reg), StubMatcher(), TemplateDrafter(),
                     out, "g", approve=approve, guard=guard, store=st, approval_timeout_s=timeout)
    return r, out


def _tr(out):
    return [json.loads(x) for x in (out / "transcript.jsonl").read_text().splitlines()]


def test_auto_deny_never_sends_the_accept(tmp_path):
    r, out = _run(tmp_path)
    acc = [m for m in _tr(out) if m["dir"] == "out" and m["purpose"] == "accept"]
    assert r.deal and len(acc) == 1 and acc[0]["sent"] is False and acc[0]["approved_by"] is None
    po = json.loads((out / "po.json").read_text())
    assert po["status"] == "awaiting_approval"
    s = Store(out / "run.db", "g")
    assert [o["status"] for o in s.rows("outbound") if '"purpose": "accept"' in o["body"]] == [
        "awaiting_approval"]


def _approve(decision):
    def pre(st):
        st.db.execute("insert into approvals values('g','g-po1','po',?,'now','owner')", (decision,))
        st.db.commit()
    return pre


def test_ask_mode_approved_sends_and_marks_human(tmp_path):
    r, out = _run(tmp_path, "ask", pre=_approve("approve"))
    po = json.loads((out / "po.json").read_text())
    assert po["status"] == "approved" and r.deal
    s = Store(out / "run.db", "g")
    sent = [json.loads(o["body"]) for o in s.rows("outbound") if o["status"] == "sent"
            and '"purpose": "accept"' in o["body"]]
    assert len(sent) == 1 and sent[0]["approved_by"] == "human" and sent[0]["sent"] is True
    assert any(json.loads(a["body"])["actor"] == "human" for a in s.rows("audit"))


def test_ask_mode_rejected_or_timeout_means_no_deal(tmp_path):
    r, out = _run(tmp_path, "ask", pre=_approve("reject"))
    assert json.loads((out / "po.json").read_text())["status"] == "rejected" and not r.deal
    r2, out2 = _run(tmp_path / "t", "ask", timeout=0.2)
    assert json.loads((out2 / "po.json").read_text())["status"] == "rejected" and not r2.deal


def test_guard_block_means_nothing_is_sent(tmp_path):
    r, out = _run(tmp_path, guard=lambda text, lang: ("g-model", "block", 0.99))
    assert not any(m["dir"] == "out" for m in _tr(out))
    assert r.holds >= 1 and not r.deal
    assert "guard model g-model blocked" in (out / "audit.jsonl").read_text()


def test_guard_pass_is_recorded_on_the_message(tmp_path):
    _, out = _run(tmp_path, guard=lambda text, lang: ("g-model", "pass", 0.9))
    outs = [m for m in _tr(out) if m["dir"] == "out"]
    assert outs and all(m["guard_verdict"] == "pass" and m["guard_model"] == "g-model"
                        for m in outs)


def test_judge_typing_replaces_the_simulator(tmp_path):
    def pre(st):
        st.db.execute("insert into human_inbound(run_id,thread_id,text,ts) "
                      "values('g','g-s1','rate 59000 per tonne, GST extra, freight included','t')")
        st.db.commit()

    _, out = _run(tmp_path, pre=pre)
    ins = [m for m in _tr(out) if m["dir"] == "in" and m["thread_id"] == "g-s1"]
    assert ins[0]["raw_text"].startswith("rate 59000") and ins[0]["read_by"] == "as_is"


def test_runner_tells_the_intent_model_when_we_are_already_negotiating(tmp_path):
    from molbhav.negotiate.stubs import StubIntake

    seen = []

    class Spy(StubIntake):
        negotiating = None

        def read(self, m):
            seen.append(self.negotiating)
            return m

    world, req, sims = stub_world()
    reg = {}
    for s in sims.values():
        s.registry = reg
    run_scenario("stub", world, req, sims, Spy(reg), StubMatcher(), TemplateDrafter(),
                 tmp_path / "o", "ng")
    assert seen[0] is False and True in seen  # first replies: not yet; after our counter: yes
