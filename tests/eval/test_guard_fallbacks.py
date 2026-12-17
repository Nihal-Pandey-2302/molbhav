import json

from molbhav.eval.guard_fallbacks import bucket, count


def test_count_and_buckets():
    rows = [
        {"call": "guard", "fallback": "HTTP 503, no time to retry"},
        {"call": "guard", "fallback": "timeout ReadTimeout"},
        {"call": "guard"},
        {"call": "intent", "fallback": "no SIE_API_KEY"},
        {"call": "extract"},
    ]
    r = count([json.dumps(x) for x in rows])
    assert r["guard"] == {"calls": 3, "fallback": 2, "why": {"http_503": 1, "timeout": 1}}
    assert r["intent"]["why"] == {"no_key": 1}
    assert bucket("Serverless stop $60 reached") == "stop_reached"
