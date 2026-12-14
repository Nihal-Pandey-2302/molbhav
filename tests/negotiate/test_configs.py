import functools
import json
import re

from molbhav.agent.llm import Reply
from molbhav.negotiate import baseline
from molbhav.negotiate.draft import TemplateDrafter
from molbhav.negotiate.frontier_intake import FrontierIntake
from molbhav.negotiate.run import run_scenario
from molbhav.negotiate.stubs import StubIntake, StubMatcher, stub_world


class FakeBaselineLLM:
    """Counter once per thread, then accept the first quote at or under walk-away."""

    def __init__(self):
        self.n = 0

    def complete(self, system, messages):
        self.n += 1
        ctx = messages[0]["content"]
        tid = re.search(r"Decide the next move on thread (\S+)\.", ctx).group(1)
        block = ctx.split(f"THREAD {tid}")[1]
        rate = float(re.findall(r"(\d{5})", block.split("[supplier]")[-1])[0])
        if "[buyer] TMT" in block:  # we already countered: take it
            deal = {"rate": rate, "rate_unit": "tonne", "gst_included": False,
                    "freight": "included", "landed_per_unit": round(rate * 1.18, 2)}
            return Reply(json.dumps({"thread": tid, "action": "accept", "reason": "ok",
                                     "message": f"Confirmed at {rate:.0f} per tonne",
                                     "deal": deal}), 100, 20)
        return Reply(json.dumps({"thread": tid, "action": "counter", "reason": "high",
                                 "message": f"TMT: can you do {rate - 2000:.0f} per tonne?"}),
                     100, 20)


def _wire(tmp_path, config, **kw):
    world, req, sims = stub_world()
    reg = {}
    for s in sims.values():
        s.registry = reg
    return world, req, sims, reg, tmp_path / "o"


def test_baseline_runs_without_ledger_claims_or_guard(tmp_path):
    world, req, sims, _reg, out = _wire(tmp_path, "baseline")
    usage = {}
    fn = functools.partial(baseline.step, backend=FakeBaselineLLM(), usage=usage)

    class ReadOnly:
        def read(self, m):
            return m

        def extract(self, m):
            return []

    r = run_scenario("stub", world, req, sims, ReadOnly(), StubMatcher(), TemplateDrafter(), out,
                     "b1", "baseline", step_fn=fn, read_only=True)
    assert r.error == "" and r.deal and usage["in"] > 0
    po = json.loads((out / "po.json").read_text())
    line = po["lines"][0]
    assert line["claimed_landed_per_unit"] and line["complete"]  # eval re-scores with the ledger
    audit = (out / "audit.jsonl").read_text()
    assert "claim_check_blocked" not in audit


class FakeExtractLLM:
    def complete(self, system, messages):
        txt = messages[0]["content"].split("MESSAGE:\n")[-1]
        m = re.search(r"(\d{5})", txt)
        if "theek" in txt:
            return Reply(json.dumps({"intent": "accept", "lines": []}), 50, 10)
        line = {"raw_item": "12 sutta saria", "sku": "TMT-12-FE500D"}
        if m:
            line.update(qty=2, qty_unit="tonne", rate=float(m.group(1)), rate_unit="tonne")
        if "GST extra" in txt:  # the answer to our question
            line.update(gst_included=False, freight="included")
        return Reply(json.dumps({"intent": "quote", "lines": [line]}), 50, 10)


def test_no_sie_frontier_reads_but_ledger_claims_and_approval_stay(tmp_path):
    world, req, sims, _reg, out = _wire(tmp_path, "no_sie")
    fi = FrontierIntake(FakeExtractLLM(), world.catalogue)
    r = run_scenario("stub", world, req, sims, fi, fi, TemplateDrafter(), out, "n1", "no_sie")
    assert r.error == "" and r.deal
    po = json.loads((out / "po.json").read_text())
    assert po["status"] == "awaiting_approval" and po["lines"][0]["complete"]
    assert fi.tokens_in > 0


def test_full_and_no_sie_differ_only_in_reading(tmp_path):
    w1, q1, s1, reg, o1 = _wire(tmp_path / "a", "full")
    r1 = run_scenario("stub", w1, q1, s1, StubIntake(reg), StubMatcher(), TemplateDrafter(), o1,
                      "f")
    w2, q2, s2, _reg2, o2 = _wire(tmp_path / "b", "no_sie")
    fi = FrontierIntake(FakeExtractLLM(), w2.catalogue)
    r2 = run_scenario("stub", w2, q2, s2, fi, fi, TemplateDrafter(), o2, "n")
    assert r1.deal and r2.deal  # same engine, ledger and rules in both


def test_named_configs_resolve_to_what_a_live_session_sets(monkeypatch):
    import argparse
    import os

    from molbhav.negotiate.cli import resolve_named

    for k in ("MOLBHAV_SIE_MODE", "MOLBHAV_INTENT_MODEL", "MOLBHAV_GUARD_MODEL", "MOLBHAV_PDF_OCR"):
        monkeypatch.setenv(k, "x")  # registers the undo, so resolve_named's os.environ writes do not leak into other tests
        monkeypatch.delenv(k)
    a = argparse.Namespace(config="all-sie", sie="stub", drafter="template", llm=None, cascade=False)
    r = resolve_named(a)
    assert (a.config, a.sie, a.drafter, a.llm) == ("full", "real", "llm", "sie-chat")
    assert r["name"] == "all-sie" and r["settings"]["engine"] == "all-sie"
    assert r["settings"]["fill_missing"] and r["settings"]["whole_rupees"]
    assert r["env"]["MOLBHAV_INTENT_MODEL"] == "serverless-chat" and os.environ["MOLBHAV_SIE_MODE"] == "live"
    b = argparse.Namespace(config="live", sie="stub", drafter="template", llm=None, cascade=False)
    assert resolve_named(b)["settings"]["engine"] == "real" and b.llm is None
    assert resolve_named(argparse.Namespace(config="full")) is None


def test_speculative_wording_is_fetched_ahead_and_refilled():
    import threading
    import time

    from molbhav.negotiate.draft import HybridDrafter

    calls: list = []

    class LLM:
        def wording(self, purpose, lang, facts):
            calls.append((purpose, lang, threading.current_thread().name))
            time.sleep(0.05)
            return "Namaste,", "Dhanyavaad."

    d = HybridDrafter(LLM())
    d.speculative = True
    d.prefetch("counter", "hinglish")
    time.sleep(0.2)  # the turn's reading and matching take longer than this
    t0 = time.time()
    text, _ = d.draft("counter", "hinglish", {"item": "TMT 12", "offer_text": "Rs 61,000 per tonne",
                                                "offer_value": 61000, "offer_record": "limit:x", "attempt": 1})
    assert time.time() - t0 < 0.04 and "Namaste" in text  # no wait for the model
    time.sleep(0.2)
    assert len(calls) == 2 and all(c[2].startswith("wording") for c in calls)  # refilled in the background
    d.draft("counter", "hinglish", {"item": "TMT 12", "offer_text": "Rs 61,000 per tonne", "offer_value": 61000,
                                    "offer_record": "limit:x", "attempt": 2})  # a redraft asks the model afresh
    assert len(calls) == 3


def test_claim_check_and_guard_run_on_the_assembled_message_with_prefetched_wording():
    """FA16: a prefetched greeting is part of the final text that is claim-checked and guarded."""
    import time

    from molbhav.contracts import InboundMessage, QuoteLine
    from molbhav.negotiate.draft import HybridDrafter
    from molbhav.negotiate.engine import Services, start, step
    from molbhav.negotiate.state import Event, State
    from molbhav.negotiate.stubs import stub_world

    seen: list = []

    class LLM:
        greeting = "Namaste bhaiya,"

        def wording(self, purpose, lang, facts):
            return self.greeting, "Dhanyavaad."

    def guard(text, lang):
        seen.append(text)
        return "stub", "pass", 0.0

    world, req, _ = stub_world()
    llm = LLM()
    d = HybridDrafter(llm)
    d.speculative = True
    st = State("r", "s", "2026-12-02", req)
    svc = Services(world, d, guard)
    st, _, _ = start(st, svc)
    d.prefetch("counter", "hinglish")
    time.sleep(0.1)
    m = InboundMessage("m1", "r-s1", "s1", "t", "text", raw_text="x", text="x", intent="quote")
    ln = QuoteLine("q1", "s1", "tmt", sku="TMT-12-FE500D", qty=2, qty_unit="tonne", rate=64000.0,
                   rate_unit="tonne", gst_included=False, freight="included")
    st, dec, outs = step(st, Event("reply", m, [ln]), svc)
    assert dec.action == "counter" and outs[0].claim_check_ok and outs[0].text.startswith("Namaste bhaiya,")
    assert any("Namaste bhaiya," in t and "Rs" in t for t in seen)  # the guard saw greeting AND figures together
    # a prefetched greeting that carries a figure is refused, never sent
    llm.greeting = "Namaste, Rs 50000 final"
    d.prefetch("counter", "hinglish")
    time.sleep(0.1)
    st2, _dec2, outs2 = step(st, Event("reply", InboundMessage("m2", "r-s1", "s1", "t", "text", raw_text="y", text="y", intent="quote"),
                                      [QuoteLine("q2", "s1", "tmt", sku="TMT-12-FE500D", qty=2, qty_unit="tonne", rate=63000.0,
                                                 rate_unit="tonne", gst_included=False, freight="included")]), svc)
    assert not any("50000" in o.text for o in outs2) and st2.blocked
