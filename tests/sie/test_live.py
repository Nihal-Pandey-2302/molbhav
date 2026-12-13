from molbhav.sie import client, live, warm


class Fake:
    def __init__(self):
        self.calls = []

    def encode(self, model, texts, **kw):
        self.calls.append(model)

    def score(self, model, q, texts, **kw):
        self.calls.append(model)

    def extract(self, model, text, **kw):
        self.calls.append(model)


def test_plan_says_what_runs_where(monkeypatch):
    monkeypatch.setenv("MOLBHAV_SIE_MODE", "live")
    monkeypatch.delenv("SIE_SERVERLESS", raising=False)
    p = live.plan()
    assert p["mode"] == "live" and "openai/whisper-large-v3-turbo" in p["serverless"]
    assert p["local_warm"] == warm.TEXT_TURN_MODELS
    monkeypatch.delenv("MOLBHAV_SIE_MODE")
    assert live.plan()["mode"] == "measured" and live.plan()["serverless"] == {}


def test_start_warms_the_local_text_set(monkeypatch):
    monkeypatch.setattr(client, "is_resident", lambda m: False)
    s = Fake()
    info = live.start(client=s)
    assert set(s.calls) == set(warm.TEXT_TURN_MODELS) and set(info["warm_up_s"]) == set(
        warm.TEXT_TURN_MODELS
    )


def test_start_registers_the_live_session_and_stop_clears_it(monkeypatch):
    from molbhav.sie import book

    monkeypatch.setattr(client, "is_resident", lambda m: True)
    live.start(client=Fake(), run_id="r9")
    assert [a["run_id"] for a in book.live_active()] == ["r9"]
    live.stop("r9")
    assert book.live_active() == []
