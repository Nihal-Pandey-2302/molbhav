from molbhav.sie import prewarm as P


def test_plan_order_and_media_off(monkeypatch):
    p = P.plan()
    assert [s["step"] for s in p][:2] == ["gemma chat", "gliner2 extract"]
    assert any("docling" in s["step"] for s in p)  # always warmed (cold PDF read: up to 13.6 s)
    assert not any("whisper" in s["step"] for s in p)  # voice only with --media
    assert any("whisper" in s["step"] for s in P.plan(media=True))


def test_plan_credits_come_from_the_card():
    gem = next(s for s in P.plan() if s["step"] == "gemma chat")
    assert gem["est_credits_per_call"] is None or gem["est_credits_per_call"] > 0


def test_flag_off_does_nothing(monkeypatch):
    monkeypatch.delenv(P.FLAG, raising=False)
    monkeypatch.setattr(P, "_done", False)
    assert P.start_background() is None


def test_start_is_idempotent(monkeypatch):
    monkeypatch.setenv(P.FLAG, "1")
    monkeypatch.setattr(P, "_done", False)
    ran = []
    monkeypatch.setattr(P, "run", lambda media=False: ran.append(media) or {})
    t = P.start_background()
    assert t is not None
    t.join(5)
    assert P.start_background() is None
    assert ran == [False]
