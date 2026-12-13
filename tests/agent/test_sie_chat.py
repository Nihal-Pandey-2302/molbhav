from molbhav.agent import llm


class _R:
    status_code = 200
    headers = {}  # noqa: RUF012

    def json(self):
        return {"choices": [{"message": {"content": " hello "}}],
                "usage": {"prompt_tokens": 12, "completion_tokens": 3, "credits_charged": 7}}


def test_sie_chat_backend_returns_tokens_and_never_touches_a_frontier(monkeypatch):
    import httpx

    from molbhav.sie import client as sc
    from molbhav.sie import llm as sllm
    from molbhav.sie import serverless as sl

    logged = []
    monkeypatch.setattr(httpx, "post", lambda *a, **k: _R())
    monkeypatch.setattr(sc, "_load_dotenv_key", lambda: "k")
    monkeypatch.setattr(sl, "budget_ok", lambda: True)
    monkeypatch.setattr(sl, "record", lambda *a, **k: None)
    monkeypatch.setattr(sllm, "log_call", lambda *a, **k: logged.append(k))
    b = llm.get_backend("sie-chat", run_id="r", label="t")
    r = b.complete("sys", [{"role": "user", "content": "hi"}])
    assert (b.name, r.text, r.tokens_in, r.tokens_out) == ("sie-chat", "hello", 12, 3)
    assert logged and logged[0]["tokens_in"] == 12 and logged[0]["credits"] == 7


def test_all_sie_engine_selects_the_sie_backend(monkeypatch):
    from molbhav.agent.live import plan

    seen = {}
    monkeypatch.setattr("molbhav.agent.llm.get_backend",
                        lambda name, model=None, **kw: seen.setdefault("name", name))
    plan._backend({"engine": "all-sie", "llm": "anthropic"}, "r")
    assert seen["name"] == "sie-chat"
