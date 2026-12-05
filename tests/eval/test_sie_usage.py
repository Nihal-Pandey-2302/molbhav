import json
from datetime import UTC, datetime

from molbhav.eval import score, sie_usage


def usage_line(ts, model="BAAI/bge-m3", call="encode", cached=None, latency=0.5, items=1, **kw):
    r = {
        "ts": ts,
        "model": model,
        "call": call,
        "items": items,
        "latency_s": latency,
        "serverless": False,
    }
    if cached is not None:
        r["cached"] = cached
    return {**r, **kw}


def write_usage(path, lines):
    path.write_text("\n".join(json.dumps(x) for x in lines) + "\n")
    return path


def scenario(run_dir, sid, audit_ts, wall_s=None, sie_calls=None, config="full"):
    d = run_dir / sid
    d.mkdir(parents=True)
    (d / "audit.jsonl").write_text(
        "\n".join(json.dumps({"ts": t, "tool": "decision", "actor": "agent"}) for t in audit_ts)
    )
    rj = {
        "run_id": run_dir.name,
        "scenario_id": sid,
        "config": config,
        "sie_calls": sie_calls or {},
    }
    if wall_s is not None:
        rj["wall_s"] = wall_s
    (d / "run.json").write_text(json.dumps(rj))
    (d / "transcript.jsonl").write_text("")
    return d


def test_parse_ts_offsets_agree():
    a = sie_usage.parse_ts("2026-12-02T14:00:00+0530")
    b = sie_usage.parse_ts("2026-12-02T08:30:00+00:00")
    c = sie_usage.parse_ts("2026-12-02T08:30:00Z")
    assert a == b == c


def test_window_join_counts_live_calls_inside_the_window(tmp_path):
    # audit in UTC 08:30:00-08:40:00 = 14:00-14:10 IST; wall_s pulls the start back to 13:58 IST
    d = scenario(
        tmp_path / "r1",
        "s1",
        ["2026-12-02T08:30:00+00:00", "2026-12-02T08:40:00+00:00"],
        wall_s=720,
    )
    log = write_usage(
        tmp_path / "u.jsonl",
        [
            usage_line("2026-12-02T13:57:59+0530"),  # before the window
            usage_line("2026-12-02T13:58:30+0530"),  # inside only thanks to wall_s
            usage_line("2026-12-02T14:05:00+0530", model="BAAI/bge-reranker-v2-m3", call="score"),
            usage_line("2026-12-02T14:06:00+0530", model="docling", call="extract", cached=True),
            usage_line("2026-12-02T14:10:00+0530"),  # on the end bound: inside
            usage_line("2026-12-02T14:10:01+0530"),  # after
        ],
    )
    u = sie_usage.load_usage(log)
    w = sie_usage.scenario_window(d)
    assert w[0] == datetime(2026, 12, 2, 8, 28, tzinfo=UTC)
    c = sie_usage.count_window(u, [w])
    assert c["live_calls"] == 3
    assert c["live_by_model"] == {"BAAI/bge-m3": 2, "BAAI/bge-reranker-v2-m3": 1}
    assert c["cache_hit_records"] == 1 and c["cache_hits_by_model"] == {"docling": 1}


def test_window_join_counts_each_call_once_when_windows_touch(tmp_path):
    rd = tmp_path / "r1"
    scenario(rd, "s1", ["2026-12-02T08:30:00+00:00", "2026-12-02T08:35:00+00:00"])
    scenario(rd, "s2", ["2026-12-02T08:35:00+00:00", "2026-12-02T08:40:00+00:00"])
    u = sie_usage.load_usage(
        write_usage(tmp_path / "u.jsonl", [usage_line("2026-12-02T14:05:00+0530")])
    )
    assert sie_usage.count_window(u, sie_usage.run_windows(rd).values())["live_calls"] == 1


def test_overlap_between_runs_is_reported(tmp_path):
    res = tmp_path / "results"
    scenario(res / "a", "s1", ["2026-12-02T08:00:00+00:00", "2026-12-02T09:00:00+00:00"])
    scenario(res / "b", "s1", ["2026-12-02T08:50:00+00:00", "2026-12-02T09:30:00+00:00"])
    scenario(res / "c", "s1", ["2026-12-02T10:00:00+00:00", "2026-12-02T10:10:00+00:00"])
    merged = res / "a-after"
    scenario(merged, "s1", ["2026-12-02T08:00:00+00:00", "2026-12-02T09:00:00+00:00"])
    (merged / "MERGED_FROM").write_text("base: a\n")
    ov = sie_usage.overlaps(sie_usage.all_run_spans(res))
    assert ov == [{"a": "a", "b": "b", "seconds": 600}]


def test_model_table_uses_runtime_constants_and_names_candidates(tmp_path):
    src = tmp_path / "src" / "molbhav" / "intake"
    src.mkdir(parents=True)
    (src / "intent_eval.py").write_text('M = "knowledgator/gliclass-instruct-large-v1.0"\n')
    u = sie_usage.load_usage(
        write_usage(
            tmp_path / "u.jsonl",
            [
                usage_line("2026-12-02T10:00:00+0530", latency=1.0, items=4),
                usage_line("2026-12-02T11:00:00+0530", latency=3.0, items=6),
                usage_line("2026-12-03T11:00:00+0530", latency=0.0, cached=True),
                usage_line(
                    "2026-12-02T12:00:00+0530",
                    model="knowledgator/gliclass-instruct-large-v1.0",
                    call="extract",
                ),
            ],
        )
    )
    rows = sie_usage.model_table(
        u, {"BAAI/bge-m3": ("item matching", "match/match.py EMBED")}, root=tmp_path
    )
    by = {r["model"]: r for r in rows}
    m = by["BAAI/bge-m3"]
    assert (m["live_calls"], m["cache_hit_records"], m["items"]) == (2, 1, 10)
    assert m["median_latency_s"] == 2.0 and m["where"] == "local"
    assert m["use"] == "item matching" and m["calls"] == ["encode"] and m["in_pipeline"]
    assert m["first"].startswith("2026-12-02") and m["last"].startswith("2026-12-03")
    c = by["knowledgator/gliclass-instruct-large-v1.0"]
    assert not c["in_pipeline"] and "not used in `full`" in c["use"]
    assert c["source"] == "intake/intent_eval.py"
    assert rows[0]["model"] == "BAAI/bge-m3"  # pipeline models first


def test_runtime_models_follow_the_code():
    rt = sie_usage.runtime_models()
    assert "voice notes" in rt["openai/whisper-large-v3-turbo"][0]
    g = rt["knowledgator/gliclass-multilang-ultra"]
    assert "intent" in g[0] and "guard" in g[0]
    assert {"BAAI/bge-m3", "BAAI/bge-reranker-v2-m3", "docling"} <= set(rt)


def test_cache_entries_by_reader(tmp_path):
    reads = tmp_path / "reads"
    reads.mkdir()
    for i, (rb, src) in enumerate([("sie_whisper", "voice")] * 2 + [("sie_ocr", "photo")]):
        (reads / f"{i}.json").write_text(json.dumps({"read_by": rb, "source": src, "text": "x"}))
    c = sie_usage.cache_entries(reads, {"sie_whisper": "whisper", "sie_ocr": "ocr"})
    assert c["total"] == 3
    assert [(x["read_by"], x["model"], x["entries"]) for x in c["by_reader"]] == [
        ("sie_ocr", "ocr", 1),
        ("sie_whisper", "whisper", 2),
    ]


def test_score_fills_sie_calls_from_the_log_and_never_shows_zero(tmp_path):
    rd = tmp_path / "run"
    scenario(rd, "s1", ["2026-12-02T08:30:00+00:00", "2026-12-02T08:40:00+00:00"])
    scenario(rd, "s2", ["2026-12-02T09:30:00+00:00", "2026-12-02T09:40:00+00:00"])
    scenario(rd, "s3", ["2026-12-02T10:30:00+00:00"], sie_calls={"extract": 2})
    log = write_usage(
        tmp_path / "u.jsonl",
        [
            usage_line("2026-12-02T14:01:00+0530"),
            usage_line("2026-12-02T14:02:00+0530"),
            usage_line("2026-12-02T15:05:00+0530", cached=True),  # s2: cache hit only
        ],
    )
    s = score.score_dir(
        rd, tmp_path / "b.json", tmp_path / "f.json", world_dir=None, usage_path=log
    )
    by = {r["scenario_id"]: r for r in s["rows"]}
    assert (by["s1"]["sie_calls"], by["s1"]["sie_calls_source"]) == (2, score.SIE_LOG_SOURCE)
    assert by["s2"]["sie_calls"] is None
    assert (by["s3"]["sie_calls"], by["s3"]["sie_calls_source"]) == (2, "run.json")
    assert s["by_config"]["full"]["sie_calls"] == 4
    md = (rd / "SUMMARY.md").read_text()
    assert "SIE calls (from bench/sie_usage.jsonl by time window)" in md
    assert score.SIE_NOTE in md


def test_refresh_changes_only_the_sie_column(tmp_path):
    rd = tmp_path / "run"
    scenario(rd, "s1", ["2026-12-02T08:30:00+00:00", "2026-12-02T08:40:00+00:00"])
    b, f = tmp_path / "b.json", tmp_path / "f.json"
    score.score_dir(rd, b, f, world_dir=None, usage_path=None)  # scored before the log join
    old_md = (rd / "SUMMARY.md").read_text()
    assert "| SIE calls |" in old_md
    u = sie_usage.load_usage(
        write_usage(tmp_path / "u.jsonl", [usage_line("2026-12-02T14:01:00+0530")] * 3)
    )
    r = sie_usage.refresh_summary(rd, u)
    assert r == {"changed": True, "problems": []}
    new = json.loads((rd / "summary.json").read_text())
    assert new["by_config"]["full"]["sie_calls"] == 3
    assert "| 3 |" in (rd / "SUMMARY.md").read_text()
    # a judged figure that moved is caught, and nothing is written
    sm = rd / "SUMMARY.md"
    sm.write_text(old_md.replace("| s1 | full | no |", "| s1 | full | yes |"))
    tampered = sm.read_text()
    r = sie_usage.refresh_summary(rd, u)
    assert r["problems"] and sm.read_text() == tampered


def test_compare_flags_a_changed_header_cell():
    md = (
        "# Run x\n\n## By config\n\n| config | scenarios | SIE calls | USD |\n|---|---|---|---|\n"
        "| full | 1 | 0 | 0.0 |\n\n## Per scenario\n"
    )
    ok = md.replace("| SIE calls |", "| SIE calls (from log) |").replace("| 0 | 0.0", "| 5 | 0.0")
    assert sie_usage.compare({}, {}, md, ok) == []
    bad = ok.replace("| 1 | 5 |", "| 2 | 5 |")
    assert sie_usage.compare({}, {}, md, bad)


def test_tagged_runs_group_by_run_id(tmp_path):
    u = sie_usage.load_usage(
        write_usage(
            tmp_path / "u.jsonl",
            [
                usage_line("2026-12-05T19:00:00+0530", run_id="live"),
                usage_line("2026-12-05T19:01:00+0530", run_id="live", cached=True),
                usage_line("2026-12-05T19:02:00+0530"),
            ],
        )
    )
    t = sie_usage.tagged_runs(u)
    assert [(x["run_id"], x["live_calls"], x["cache_hit_records"]) for x in t] == [("live", 1, 1)]


def test_live_session_counts_only_the_committed_run(tmp_path):
    live = tmp_path / "sie-live-x"
    live.mkdir()
    steps = [
        {"step": 1, "ok": True, "sie_calls": [{"model": "-", "latency_s": 0.02}]},
        {
            "step": 2,
            "ok": True,
            "sie_calls": [
                {"model": "BAAI/bge-m3", "latency_s": 2.5},
                {"model": "BAAI/bge-m3", "latency_s": 0.2},
            ],
        },
    ]
    (live / "log.jsonl").write_text("\n".join(json.dumps(s) for s in steps))
    u = sie_usage.load_usage(
        write_usage(
            tmp_path / "u.jsonl",
            [
                usage_line(
                    "2026-12-05T19:20:00+0530", latency=7.0, run_id="sie-live-x"
                ),  # earlier run
                usage_line("2026-12-05T19:32:00+0530", latency=2.5001, run_id="sie-live-x"),
                usage_line("2026-12-05T19:32:01+0530", latency=0.2, run_id="sie-live-x"),
                usage_line("2026-12-05T19:32:02+0530", latency=0.2, run_id="other"),
            ],
        )
    )
    ls = sie_usage.live_session(u, live)
    assert ls["calls_in_session_log"] == 2 and ls["calls_matched_in_usage_log"] == 2
    assert ls["calls_by_model"] == {"BAAI/bge-m3": 2}
    assert ls["other_lines_with_this_run_id"] == 1
    assert ls["first"].startswith("2026-12-05T19:32:00")
