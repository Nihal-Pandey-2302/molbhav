"""Live routing: every warm tick touches the routed (Serverless) copies AND the local copies of the text-turn models.

Before this, `keep_warm` sent bge-m3 and the reranker to Serverless, so their local copies (the fallback behind the
Serverless deadline) never loaded, and the container's idle evictor (600 s) dropped gliclass after ten quiet minutes."""

import molbhav.sie as sie_pkg
from molbhav.sie import client as c
from molbhav.sie import warm, warm_final
from molbhav.sie.warm import TEXT_TURN_MODELS


class StubSie:
    calls: list = []  # noqa: RUF012 CI lint: behaviour-neutral, 2026-12-19

    def __init__(self, *a, local_only=False, **kw):
        self.local_only = local_only

    def _rec(self, model):
        StubSie.calls.append((model, "local" if self.local_only else "routed"))

    def encode(self, model, *a, **kw):
        self._rec(model)

    def score(self, model, *a, **kw):
        self._rec(model)

    def extract(self, model, *a, **kw):
        self._rec(model)


def test_each_tick_touches_routed_and_local_copies(monkeypatch, tmp_path):
    StubSie.calls = []
    routed = []
    monkeypatch.setattr(sie_pkg, "Sie", StubSie)
    monkeypatch.setattr(warm, "Sie", StubSie)
    monkeypatch.setattr(c, "_load_dotenv_key", lambda: "k")
    monkeypatch.setattr(warm_final, "warm_calls", lambda key: [(n, lambda n=n: routed.append(n)) for n in ("bge-m3 embed", "gemma chat", "photo OCR", "docling PDF", "whisper")])
    monkeypatch.setenv("MOLBHAV_WARM_LOCK", str(tmp_path / "warm.lock"))
    warm_final.main(every=0, once=True)
    local = {m for m, w in StubSie.calls if w == "local"}
    assert local == set(TEXT_TURN_MODELS)  # all three local copies, on a local-only client
    assert not [m for m, w in StubSie.calls if w == "routed"]  # the local probe never goes through routing
    assert {"bge-m3 embed", "gemma chat", "photo OCR", "docling PDF"} <= set(routed)  # and the routed copies were warmed in the same tick


def test_local_only_client_has_no_remote(monkeypatch):
    monkeypatch.setattr(c, "_load_dotenv_key", lambda: "k")
    monkeypatch.setattr(c.sl, "enabled", lambda: True)
    assert c.Sie(local_only=True)._remote is None
    assert c.Sie()._remote is not None
