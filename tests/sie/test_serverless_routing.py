import json
import threading

import pytest

from molbhav.sie import client, serverless


class FakeSDK:
    def __init__(self, fail: Exception | None = None, credits: int = 40):
        self.calls, self.fail, self.credits = [], fail, credits

    def _res(self, n=1):
        return [{"dense": [0.0], "request": {"credits_debited": self.credits}} for _ in range(n)]

    def encode(self, model, items, **kw):
        self.calls.append(("encode", model))
        if self.fail:
            raise self.fail
        return self._res(len(items))

    def extract(self, model, item, **kw):
        self.calls.append(("extract", model))
        if self.fail:
            raise self.fail
        return {"entities": [], "request": {"credits_debited": self.credits}}

    def score(self, model, q, items, **kw):
        self.calls.append(("score", model))
        return {"scores": [], "request": {"credits_debited": self.credits}}


def make(tmp_path, monkeypatch, remote, local=None):
    monkeypatch.setattr(client, "USAGE_PATH", tmp_path / "u.jsonl")
    s = client.Sie.__new__(client.Sie)
    s.url, s.serverless, s.api_key, s.timeout_s = "http://localhost:8080", False, None, 5
    s._c, s._remote, s._served = local or FakeSDK(), remote, threading.local()
    return s


def usage(tmp_path):
    return [json.loads(ln) for ln in (tmp_path / "u.jsonl").read_text().splitlines()]


@pytest.fixture(autouse=True)
def _budget_and_ledger(monkeypatch):
    monkeypatch.setattr(serverless, "budget_ok", lambda: True)
    recorded = []
    monkeypatch.setattr(
        serverless, "record", lambda run, model, cost: recorded.append((model, cost))
    )
    return recorded


def test_routed_model_goes_to_serverless_without_touching_the_local_server(
    tmp_path, monkeypatch, _budget_and_ledger
):
    remote, local = FakeSDK(), FakeSDK()
    monkeypatch.setattr(client, "restart_server", lambda *a, **k: pytest.fail("local restart"))
    s = make(tmp_path, monkeypatch, remote, local)
    s.encode("BAAI/bge-m3", ["a", "b"])
    assert remote.calls == [("encode", "BAAI/bge-m3")] and local.calls == []
    rec = usage(tmp_path)[-1]
    assert rec["serverless"] is True and rec["base_url"] == serverless.SERVERLESS_URL
    assert rec["credits_debited"] == 40 and abs(rec["est_cost_usd"] - 0.0004) < 1e-9
    assert _budget_and_ledger == [("BAAI/bge-m3", pytest.approx(0.0004))]


def test_substitutes_stay_local_until_switched_on(tmp_path, monkeypatch):
    remote, local = FakeSDK(), FakeSDK()
    monkeypatch.delenv("SIE_SERVERLESS_SUBSTITUTES", raising=False)
    s = make(tmp_path, monkeypatch, remote, local)
    s.score("BAAI/bge-reranker-v2-m3", "q", ["a"])
    assert remote.calls == [] and local.calls == [("score", "BAAI/bge-reranker-v2-m3")]


def test_substitutes_are_chosen_one_by_one(monkeypatch):
    monkeypatch.setenv("SIE_SERVERLESS_SUBSTITUTES", "ocr")
    r = serverless.route()
    assert r["PaddlePaddle/PaddleOCR-VL-1.5:transformers"] == "lightonai/LightOnOCR-3-4B"
    assert "BAAI/bge-reranker-v2-m3" not in r and "BAAI/bge-m3" in r
    monkeypatch.setenv("SIE_SERVERLESS_SUBSTITUTES", "ocr,rerank")
    assert "BAAI/bge-reranker-v2-m3" in serverless.route()
    monkeypatch.delenv("SIE_SERVERLESS_SUBSTITUTES")
    assert "PaddlePaddle/PaddleOCR-VL-1.5:transformers" not in serverless.route()


def test_substitute_model_id_is_used_on_serverless(tmp_path, monkeypatch):
    monkeypatch.setenv("SIE_SERVERLESS_SUBSTITUTES", "on")
    remote = FakeSDK()
    s = make(tmp_path, monkeypatch, remote)
    s.score("BAAI/bge-reranker-v2-m3", "q", ["a"])
    assert remote.calls == [("score", "Qwen/Qwen3-Reranker-0.6B")]
    assert usage(tmp_path)[-1]["served_model"] == "Qwen/Qwen3-Reranker-0.6B"


def test_model_not_on_serverless_stays_local(tmp_path, monkeypatch):
    remote, local = FakeSDK(), FakeSDK()
    s = make(tmp_path, monkeypatch, remote, local)
    s.extract("knowledgator/gliclass-multilang-ultra", "text", labels=["a"])
    assert remote.calls == [] and local.calls == [
        ("extract", "knowledgator/gliclass-multilang-ultra")
    ]
    assert usage(tmp_path)[-1]["serverless"] is False


def test_failed_serverless_call_falls_back_to_local_and_says_so(tmp_path, monkeypatch):
    remote, local = FakeSDK(fail=RuntimeError("503 PROVISIONING")), FakeSDK()
    s = make(tmp_path, monkeypatch, remote, local)
    s.encode("BAAI/bge-m3", "x")
    assert local.calls == [("encode", "BAAI/bge-m3")]
    rec = usage(tmp_path)[-1]
    assert rec["serverless"] is False and "503 PROVISIONING" in rec["fallback"]


def test_stop_at_the_budget_sends_everything_local(tmp_path, monkeypatch):
    monkeypatch.setattr(serverless, "budget_ok", lambda: False)
    remote, local = FakeSDK(), FakeSDK()
    s = make(tmp_path, monkeypatch, remote, local)
    s.encode("BAAI/bge-m3", "x")
    assert remote.calls == [] and len(local.calls) == 1


def test_no_remote_client_means_everything_is_local(tmp_path, monkeypatch):
    local = FakeSDK()
    s = make(tmp_path, monkeypatch, None, local)
    s.encode("BAAI/bge-m3", "x")
    assert len(local.calls) == 1


def test_a_key_alone_changes_nothing_without_live_mode(monkeypatch):
    monkeypatch.setattr(client, "_load_dotenv_key", lambda: "k")
    monkeypatch.delenv("MOLBHAV_SIE_MODE", raising=False)
    monkeypatch.delenv("SIE_SERVERLESS", raising=False)
    assert client.Sie(timeout_s=1)._remote is None  # the measured path stays local


def test_live_mode_turns_routing_on_and_picks_ocr_substitute(monkeypatch):
    monkeypatch.setattr(client, "_load_dotenv_key", lambda: "k")
    monkeypatch.setenv("MOLBHAV_SIE_MODE", "live")
    monkeypatch.delenv("SIE_SERVERLESS", raising=False)
    monkeypatch.delenv("SIE_SERVERLESS_SUBSTITUTES", raising=False)
    assert client.Sie(timeout_s=1)._remote is not None
    r = serverless.route()
    assert r["PaddlePaddle/PaddleOCR-VL-1.5:transformers"] == "lightonai/LightOnOCR-3-4B"
    assert "BAAI/bge-reranker-v2-m3" not in r and "knowledgator/gliclass-multilang-ultra" not in r


def test_off_switch_wins_even_in_live_mode_and_no_key_means_no_remote(monkeypatch):
    monkeypatch.setattr(client, "_load_dotenv_key", lambda: "k")
    monkeypatch.setenv("MOLBHAV_SIE_MODE", "live")
    monkeypatch.setenv("SIE_SERVERLESS", "off")
    assert client.Sie(timeout_s=1)._remote is None
    monkeypatch.setenv("SIE_SERVERLESS", "auto")
    monkeypatch.setattr(client, "_load_dotenv_key", lambda: None)
    assert client.Sie(timeout_s=1)._remote is None


def test_chat_credits_come_from_usage_credits_charged():
    assert (
        serverless.chat_credits(
            {"usage": {"credits_charged": 2, "credits_charged_decimal": "2.000000"}}
        )
        == 2
    )
    assert serverless.chat_credits({"usage": {}}) is None and serverless.chat_credits({}) is None
