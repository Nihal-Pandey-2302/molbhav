"""FH32: 'Models, chosen with SIE' comes from sie's models.json as written; nothing is typed into the page."""

import json

from molbhav.ui import console


def test_advisor_rows_pass_through(tmp_path):
    rows = [{"task": "rerank", "used_for": "item matching", "sie_best": "Qwen/Qwen3-Reranker-4B", "sie_fast": None,
             "basis": "ranked", "ours": "BAAI/bge-reranker-v2-m3", "status": "adopted_setting",
             "measured": "ties on 198 mentions", "evidence": ["bench/results/x"], "extra": 1}]
    p = tmp_path / "models.json"
    p.write_text(json.dumps({"generated": "2026-12-14", "rows": rows}))
    m = console.advisor_models(p)
    assert m["generated"] == "2026-12-14" and m["file"] == "models.json"
    assert m["rows"] == [{k: v for k, v in rows[0].items() if k != "extra"}]


def test_missing_or_empty_file_gives_no_panel(tmp_path):
    assert console.advisor_models(tmp_path / "nope.json") is None
    (tmp_path / "e.json").write_text('{"rows": []}')
    assert console.advisor_models(tmp_path / "e.json") is None
    (tmp_path / "bad.json").write_text("{")
    assert console.advisor_models(tmp_path / "bad.json") is None


def test_repo_file_reaches_the_console_config():
    m = console.advisor_models()
    if m is None:
        return  # sie's file not generated in this checkout
    assert m["file"] == "bench/results/sie-advisor-panel/models.json" and len(m["rows"]) >= 1
    page = (console.ROOT / "src/molbhav/ui/static/console.html").read_text()
    assert "Models, chosen with SIE" in page and "modelsBox(true)" in page and "modelsBox(false)" in page


def test_sie_card_states(tmp_path, monkeypatch):
    """FS38 card: nothing before the first SIE call, the card's own fields after, a readable error on a bad log."""
    monkeypatch.setattr(console, "live_root", lambda: tmp_path / "live")
    assert console.sie_card("nope", tmp_path) == {"card": None}
    import shutil

    sample = console.ROOT / "bench/results/sie-card-sample/sie_card.json"
    src = json.loads(sample.read_text())["sources"]["sie"]
    if not (console.ROOT / src).exists():
        return  # the rehearsal folder is local only
    shutil.copy(console.ROOT / src, tmp_path / "sie_usage.jsonl")
    c = console.sie_card("nope", tmp_path)["card"]
    assert c["sie_calls"] > 0 and 0 <= c["sie_share_pct"] <= 100 and c["line"].startswith("This negotiation")
    (tmp_path / "sie_usage.jsonl").write_text("{not json\n")
    r = console.sie_card("nope", tmp_path)
    assert r["card"] is None or r["card"]["sie_calls"] in (0, None) or "error" in r
