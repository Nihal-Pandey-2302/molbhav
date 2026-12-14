"""FA57: typed upstream_degraded / upstream_recovered events per service, the turn marked with what fell back, and no accept or
order from a figure read on a fallback."""
from test_po_equals_accept_fa51 import _events, _feed, _line, _session

from molbhav.agent.fault import FallbackBackend, HardenedMatcher, hardened_guard


def _kinds(s, kind):
    return [e["body"] for e in s.store.events_since(0) if e["kind"] == kind]


class Boom:
    def __init__(self, exc):
        self.exc, self.fail = exc, True

    def __call__(self, *a, **k):
        if self.fail:
            raise self.exc
        return ("ok", "pass", 1.0)


def test_a_failing_guard_opens_one_serverless_episode_and_recovers(tmp_path):
    s = _session(tmp_path)
    inner = Boom(TimeoutError("read timeout"))
    g = hardened_guard(inner, s._notifier())
    g("hello", "en")
    g("hello again", "en")  # still failing: no second event with nothing changed
    ev = _kinds(s, "upstream_degraded")
    assert len(ev) == 1 and ev[0]["service"] == "serverless" and ev[0]["kind"] == "timeout"
    assert ev[0]["affects"] == ["guard"] and ev[0]["fallback"] == {"guard": "rules"} and ev[0]["attempts"] == 1 and ev[0]["update"] is False
    assert ev[0]["model"] == "SIE Serverless" and ev[0]["since"] and ev[0]["last_try_at"] and ev[0]["text"]
    inner.fail = False
    g("fine now", "en")
    rec = _kinds(s, "upstream_recovered")
    assert len(rec) == 1 and rec[0]["service"] == "serverless" and rec[0]["since"] == ev[0]["since"] and rec[0]["degraded_event_id"]


def test_a_failing_local_matcher_is_the_sie_local_service(tmp_path):
    s = _session(tmp_path)

    class M:
        fail = True

        def match(self, raw, cat):
            if self.fail:
                raise ConnectionError("connection refused")
            return "matched"

    inner = M()
    hm = HardenedMatcher(inner, s._notifier())
    r = hm.match("12 sutta", {})
    assert r.sku is None  # the item is asked about, never guessed
    ev = _kinds(s, "upstream_degraded")
    assert ev and ev[0]["service"] == "sie_local" and ev[0]["kind"] == "unavailable" and ev[0]["fallback"] == {"match": "ask_which_item"}
    inner.fail = False
    hm.match("12 sutta", {})
    assert _kinds(s, "upstream_recovered")[0]["service"] == "sie_local"


def test_a_failing_anthropic_call_falls_back_and_recovers_when_the_primary_answers(tmp_path):
    s = _session(tmp_path)

    class P:
        fail = True

        def complete(self, system, messages, images=None):
            if self.fail:
                raise RuntimeError("429 rate limit")
            return "primary"

    class B:
        def complete(self, system, messages, images=None):
            return "backup"

    cb = s._notifier()
    fb = FallbackBackend([P(), B()], on_fallback=cb)
    assert fb.complete("s", []) == "backup"
    ev = _kinds(s, "upstream_degraded")
    assert ev and ev[0]["service"] == "anthropic" and ev[0]["kind"] == "rate_limited" and ev[0]["fallback"] == {"model": "backup_model"}
    fb.chain[0].fail = False
    fb.complete("s", [])
    assert _kinds(s, "upstream_recovered")[0]["service"] == "anthropic"


def test_waiting_threads_are_named_and_a_new_affected_step_updates_the_open_episode(tmp_path):
    s = _session(tmp_path)
    tid = next(iter(s.state.threads))
    s._turn_threads[tid] = 1
    cb = s._notifier()
    cb("guard_down", "timeout")
    cb("intent_down", "timeout")  # the same service, another step: one episode, updated
    ev = _kinds(s, "upstream_degraded")
    assert len(ev) == 2 and ev[0]["update"] is False and ev[1]["update"] is True and ev[1]["since"] == ev[0]["since"]
    assert ev[0]["waiting_threads"] == [{"thread_id": tid, "supplier_id": "S10"}]
    assert ev[1]["affects"] == ["guard", "intent"] and ev[1]["attempts"] == 2
    s.upstream.ok("guard")
    assert not _kinds(s, "upstream_recovered")  # intent is still failing
    s.upstream.ok("intent")
    rec = _kinds(s, "upstream_recovered")
    assert len(rec) == 1 and rec[0]["waiting_threads"][0]["supplier_id"] == "S10"


def test_a_figure_read_on_the_backup_model_is_marked_and_never_accepted(tmp_path):
    s = _session(tmp_path)
    real_extract = s.plan.intake.extract

    def extract(m):
        s.notice("api_fallback", "RuntimeError: 503 unavailable")  # the frontier call failed mid-read; the backup answered
        return real_extract(m)

    s.plan.intake.extract = extract
    tid = _feed(s, "m1", "55000 per tonne", [_line("m1", 55000.0)])
    th = s.state.threads[tid]
    q = [e["body"] for e in s.store.events_since(0) if e["kind"] == "quote"][-1]
    assert q["degraded"] == [{"service": "anthropic", "step": "model", "fell_back_to": "backup_model"}]
    tm = [e["body"] for e in s.store.events_since(0) if e["kind"] == "timings"][-1]
    dec = [e["body"] for e in s.store.events_since(0) if e["kind"] == "decision"][-1]
    assert tm["degraded"] and dec["degraded"]
    assert th.rate_unconfirmed is True  # asked to confirm in writing
    _feed(s, "m2", "ok done", [], intent="accept")
    assert not any(b.get("purpose") == "accept" for b in _events(s, "message_out"))
    s._maybe_raise(force=True)
    assert s.po_open is None and not _events(s, "approval_needed")  # no order from a degraded read
