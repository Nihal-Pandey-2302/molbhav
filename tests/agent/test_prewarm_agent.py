from molbhav.agent.live import prewarm as pw


def test_prewarm_skips_a_stub_engine_and_never_raises():
    pw._done = None
    r = pw.prewarm({"engine": "stub"})
    assert r["ok"] is False and r["skipped"] == "stub engine"


def test_prewarm_makes_one_wording_call_and_reports_the_backends_own_tokens(monkeypatch):
    pw._done = None
    calls = []

    class R:
        tokens_in, tokens_out, text = 123, 17, "{}"

    class B:
        def complete(self, system, msgs):
            calls.append((system, msgs))
            return R()

    from molbhav.agent.live import plan as planmod

    monkeypatch.setattr(planmod, "_backend", lambda st, rid: B())
    r = pw.prewarm({"engine": "real"})
    assert r["ok"] and r["tokens_in"] == 123 and r["tokens_out"] == 17 and len(calls) == 1
    assert pw.prewarm({"engine": "real"})["skipped"] == "already warmed" and len(calls) == 1
    pw._done = None
