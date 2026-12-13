from molbhav.sie import client, warm


class Fake:
    def __init__(self):
        self.calls = []

    def encode(self, model, texts, **kw):
        self.calls.append(("encode", model))

    def score(self, model, query, texts, **kw):
        self.calls.append(("score", model))

    def extract(self, model, text, **kw):
        self.calls.append(("extract", model))


def test_keep_warm_loads_only_what_is_missing(monkeypatch):
    resident = {"BAAI/bge-m3"}
    monkeypatch.setattr(client, "is_resident", lambda m: m in resident)
    s = Fake()
    out = warm.keep_warm(s)
    assert set(out) == set(warm.TEXT_TURN_MODELS)
    models_called = [m for _, m in s.calls]
    assert "BAAI/bge-m3" not in models_called  # already resident: no call
    assert "BAAI/bge-reranker-v2-m3" in models_called
    assert "knowledgator/gliclass-multilang-ultra" in models_called


def test_keep_warm_does_nothing_when_all_resident(monkeypatch):
    monkeypatch.setattr(client, "is_resident", lambda m: True)
    s = Fake()
    warm.keep_warm(s)
    assert s.calls == []


def test_the_text_turn_set_fits_the_container_budget():
    need = sum(client.NEED_GB.get(m, client.LIGHT_NEED_GB) for m in warm.TEXT_TURN_MODELS)
    assert (
        need + client.HEADROOM / client.GB <= 14.0 + 3.0
    )  # measured sum is lower than the budget sum
