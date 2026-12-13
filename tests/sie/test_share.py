import json

from molbhav.sie.share import build


def test_share_counts_sie_and_frontier(tmp_path):
    (tmp_path / "sie_usage.jsonl").write_text(
        "\n".join(json.dumps(r) for r in [
            {"step": "intent", "latency_s": 1.0, "credits_debited": 10, "serverless": True},
            {"call": "extract", "latency_s": 0.5, "credits_debited": 1, "serverless": True},
        ]) + "\n{half"
    )
    (tmp_path / "spend.jsonl").write_text(
        "\n".join(json.dumps(r) for r in [
            {"stream": "llm", "label": "agent:x", "tokens_in": 10, "tokens_out": 5, "usd": 0.01},
            {"stream": "llm", "label": "sim:S01", "usd": 1},
            {"stream": "sie", "label": "serverless", "usd": 1},
        ])
    )
    d = build(tmp_path)
    assert d["sie"]["steps"] == 2 and d["sie"]["credits"] == 11 and d["sie"]["by_step"]["read"]["steps"] == 1
    assert d["frontier"]["steps"] == 1 and d["frontier"]["simulated_supplier_calls_not_counted"] == 1
    assert d["sie_share_of_steps"] == 0.667
