from molbhav.sie import final_routes as fr


def test_percentile_and_summary():
    assert fr.pct([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], 0.9) == 10
    rows = [{"call": "extract", "model": "m", "serverless": True, "latency_s": 1.0, "credits_debited": 10, "cached": False},
            {"call": "extract", "model": "m", "serverless": True, "latency_s": 3.0, "credits_debited": 10, "cached": False, "fallback": "429 busy"}]
    res = fr.summarise({"a": {"rows": rows, "sessions": 2}})
    assert res["total"]["credits"] == 20 and res["total"]["credits_per_session"] == 10
    assert res["by_call"]["extract | m | serverless"]["p50"] == 3.0
    assert any("429" in k for k in res["errors"])
