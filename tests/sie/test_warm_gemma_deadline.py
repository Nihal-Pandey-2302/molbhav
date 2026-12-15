"""The Gemma warm call must wait out a cold replica (real-quotes run: cold Gemma took 7-90 s; a 10 s deadline failed the warm)."""

from molbhav.sie import preflight


def test_gemma_warm_call_waits_for_a_cold_replica(monkeypatch):
    seen = {}
    import molbhav.sie.llm as llm

    monkeypatch.setattr(llm, "chat_text", lambda *a, **k: seen.update(k) or "ok")
    calls = dict(preflight.warm_calls("key"))
    calls["gemma chat"]()
    assert seen["deadline_s"] >= 60
