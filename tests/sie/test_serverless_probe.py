from molbhav.sie import serverless, serverless_probe


class FakeSDK:
    def __init__(self, bad: set[str] = frozenset()):
        self.bad, self.seen = bad, []

    def _go(self, model):
        self.seen.append(model)
        if model in self.bad:
            raise RuntimeError("404 model not found")
        return {"request": {"credits_debited": 50}}

    def extract(self, model, item, **kw):
        return self._go(model)

    def encode(self, model, items, **kw):
        return self._go(model)

    def score(self, model, q, items, **kw):
        return self._go(model)


def test_probe_reports_which_models_answered(monkeypatch):
    monkeypatch.setattr(serverless, "budget_ok", lambda: True)
    monkeypatch.setattr(serverless, "record", lambda *a: None)
    sdk = FakeSDK(bad={"lightonai/LightOnOCR-3-4B"})
    rows = serverless_probe.run(
        sdk, chat=lambda m, msgs: {"choices": [{"message": {"content": "Safety: Unsafe"}}]}
    )
    assert len(rows) == len(serverless_probe.calls(sdk)) + 1
    bad = [r for r in rows if not r["ok"]]
    assert [r["model"] for r in bad] == ["PaddlePaddle/PaddleOCR-VL-1.5:transformers"]
    assert "404" in bad[0]["error"]
    ok = next(r for r in rows if r["model"] == "BAAI/bge-m3")
    assert ok["credits"] == 50 and abs(ok["usd"] - 0.0005) < 1e-9
    text = serverless_probe.summary(rows)
    assert "6 of 7 answered" in text


def test_probe_stops_at_the_budget(monkeypatch):
    monkeypatch.setattr(serverless, "budget_ok", lambda: False)
    sdk = FakeSDK()
    rows = serverless_probe.run(sdk)
    assert sdk.seen == [] and all("stopped" in r["error"] for r in rows)


def test_dry_run_lists_the_plan_and_calls_nothing(capsys):
    assert serverless_probe.main(["--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "BAAI/bge-m3" in out and "gliclass-multilang-ultra" in out


def test_catalogue_parse_finds_serverless_cards():
    from molbhav.sie.serverless_models import serverless_slugs, slug

    html = (
        '<li data-serverless="true"><a href="/models/baai-bge-m3--encode">x</a></li>'
        '<li data-not-on-serverless="1"><a href="/models/foo-bar">y</a></li>'
        '<li data-serverless="true"><a href="/models/docling">z</a></li>'
    )
    assert serverless_slugs(html) == {"baai-bge-m3", "docling"}
    assert (
        slug("BAAI/bge-m3") == "baai-bge-m3"
        and slug("Qwen/Qwen3Guard-Gen-4B") == "qwen-qwen3guard-gen-4b"
    )
