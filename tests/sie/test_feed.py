import json

from molbhav.sie import client
from molbhav.sie.feed import UsageFeed, row


def test_row_shapes_a_usage_line_for_the_screen():
    r = row({"ts": "t", "run_id": "r1", "model": "BAAI/bge-m3", "call": "encode", "items": 3, "latency_s": 0.4,
             "serverless": False, "cached": False})  # fmt: skip
    assert (
        r["step"] == "match item"
        and r["run_id"] == "r1"
        and r["latency_s"] == 0.4
        and r["serverless"] is False
    )
    assert (
        row({"model": "openai/whisper-large-v3-turbo", "cached": True})["step"] == "remembered read"
    )
    s = row(
        {
            "model": "BAAI/bge-reranker-v2-m3",
            "serverless": True,
            "served_model": "Qwen/Qwen3-Reranker-0.6B",
        }
    )
    assert s["serverless"] is True and s["served_model"] == "Qwen/Qwen3-Reranker-0.6B"


def test_poll_returns_only_new_whole_lines(tmp_path):
    p = tmp_path / "u.jsonl"
    feed = UsageFeed(p)
    assert feed.poll() == []
    p.write_text(
        json.dumps({"model": "docling", "call": "extract"}) + "\n" + '{"model": "BAAI/b'
    )  # half-written
    assert [r["step"] for r in feed.poll()] == ["read PDF"]
    with p.open("a") as f:
        f.write('ge-m3", "call": "encode"}\n')
    assert [r["step"] for r in feed.poll()] == ["match item"] and feed.poll() == []
    p.write_text(
        json.dumps({"model": "fastino/gliner2-large-v1", "call": "extract"}) + "\n"
    )  # replaced, shorter
    assert [r["step"] for r in feed.poll()] == ["extract fields"]


def test_live_session_can_redirect_usage_after_import(tmp_path, monkeypatch):
    monkeypatch.setenv("SIE_USAGE_PATH", str(tmp_path / "live" / "run1" / "sie_usage.jsonl"))
    client._log({"model": "docling", "call": "extract"})
    assert (tmp_path / "live" / "run1" / "sie_usage.jsonl").exists()
