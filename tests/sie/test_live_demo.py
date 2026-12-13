from molbhav.sie.live_demo import WIDTH, clip, endpoint, fmt_s, header, summary_table, wrap


def test_header_and_endpoint():
    assert header("extract", "openai/whisper-large-v3-turbo", "voice note (Marathi)") == (
        "$ SIE extract · openai/whisper-large-v3-turbo · voice note (Marathi)"
    )
    assert endpoint("score", "BAAI/bge-reranker-v2-m3") == "POST /v1/score/BAAI/bge-reranker-v2-m3"


def test_clip_collapses_whitespace_and_cuts():
    assert clip("a\n  b\tc") == "a b c"
    out = clip("x" * 200, 20)
    assert len(out) == 20 and out.endswith("…")


def test_wrap_keeps_lines_under_width_and_marks_cut():
    lines = wrap("नमस्कार साहेब " * 60, max_lines=3, indent="    ")
    assert len(lines) == 3
    assert all(len(ln) < 100 and len(ln) <= WIDTH + 1 for ln in lines)
    assert lines[-1].endswith("…") and all(ln.startswith("    ") for ln in lines)
    assert wrap("short") == ["  short"]
    assert wrap("") == ["  "]


def test_fmt_s():
    assert fmt_s(0.4213) == "421 ms"
    assert fmt_s(51.27) == "51.3 s"
    assert fmt_s(None) == "-"


def test_summary_table_rows():
    recs = [
        {
            "step": 1,
            "title": "voice",
            "ok": True,
            "result": "a | b",
            "cold": True,
            "sie_latency_s": 12.5,
            "sie_calls": [{"model": "m1"}, {"model": "m1"}, {"model": "m2"}],
        },
        {
            "step": 2,
            "title": "pdf",
            "ok": False,
            "error": "boom",
            "model": "docling",
            "cold": None,
            "sie_latency_s": None,
            "sie_calls": [],
        },
    ]
    t = summary_table(recs).splitlines()
    assert len(t) == 4
    assert "`m1, m2`" in t[2] and "12.5 s" in t[2] and "| yes |" in t[2] and "a / b" in t[2]
    assert "FAILED: boom" in t[3] and "`docling`" in t[3] and "| - |" in t[3]
