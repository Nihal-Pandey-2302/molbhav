import json

from molbhav.sie import session_card


def _row(model, step_s, serverless=True, credits=10, **kw):
    return {"call": "x", "model": model, "latency_s": step_s, "serverless": serverless, "credits": credits, "step": "match", **kw}


def test_card_numbers_come_from_the_usage_logs(tmp_path):
    rows = [_row("BAAI/bge-m3", 0.5), _row("BAAI/bge-m3", 0.7, serverless=False, credits=0, fallback="timeout")]
    (tmp_path / "sie_usage.jsonl").write_text("\n".join(json.dumps(r) for r in rows))
    c = session_card.build(tmp_path)
    assert c["sie_calls"] == 2 and c["local_calls"] == c["sie_calls"] - c["serverless_calls"] and c["fallbacks"] == 1
    assert c["credits"] == sum(m["credits"] for m in c["by_model"]) and str(c["sie_calls"]) in c["line"]
    assert session_card.write(tmp_path).exists()


def test_a_session_with_no_usage_file_yet_gives_an_empty_card(tmp_path):
    c = session_card.build(tmp_path)
    assert c["sie_calls"] == 0 and c["line"] == "" and c["sie_share_pct"] is None
