from molbhav.sie import preflight


def _names(monkeypatch, subs):
    if subs:
        monkeypatch.setenv("SIE_SERVERLESS_SUBSTITUTES", subs)
    else:
        monkeypatch.delenv("SIE_SERVERLESS_SUBSTITUTES", raising=False)
    monkeypatch.setenv("MOLBHAV_SIE_MODE", "live")
    return [n for n, _ in preflight.warm_calls("k")]


def test_rerank_route_is_warmed_only_when_the_substitute_is_on(monkeypatch):
    assert "rerank (Serverless)" in _names(monkeypatch, "rerank")
    assert "rerank (Serverless)" not in _names(monkeypatch, "")
