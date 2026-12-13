import json

from molbhav.ui import export, fixture


def test_export_writes_static_replay(tmp_path):
    runs = tmp_path / "results" / "run-a" / "scn"
    runs.mkdir(parents=True)
    db = runs / "run.db"
    run_id = fixture.build(db)
    out = tmp_path / "site"
    ids = export.export(out, runs=[tmp_path / "results" / "run-a"], root=tmp_path,
                        buyer=fixture.BUYER, catalogue=fixture.CATALOGUE)
    assert ids == [run_id]
    listing = json.loads((out / "data" / "runs.json").read_text())
    assert listing["default"] == run_id and listing["runs"][0]["run_id"] == run_id
    view = (out / "data" / "view" / f"{run_id}.json").read_text()
    v = json.loads(view)
    assert {t["thread_id"] for t in v["threads"]} == {"t1", "t2", "t3"}
    assert "/home/" not in view and str(tmp_path) not in view
    page = (out / "index.html").read_text()
    assert "window.MOLBHAV_STATIC=" in page and "data/runs.json" in page and (out / "molbhav.css").exists()
    assert json.loads((out / "data" / "config.json").read_text())["catalogue"]
    sie = json.loads((out / "data" / "sie" / f"{run_id}.json").read_text())  # the run's own SIE log, or empty
    assert "calls" in sie and "feed" in sie


def test_export_sie_log_names_no_machine_path(tmp_path):
    runs = tmp_path / "results" / "run-a" / "scn"
    runs.mkdir(parents=True)
    run_id = fixture.build(runs / "run.db")
    (runs / "sie_usage.jsonl").write_text(json.dumps(
        {"ts": "2026-12-13T10:00:00Z", "call": "extract", "model": "fastino/gliner2-large-v1", "latency_s": 1.2,
         "serverless": True}) + "\n")
    out = tmp_path / "site"
    export.export(out, runs=[tmp_path / "results" / "run-a"], root=tmp_path,
                  buyer=fixture.BUYER, catalogue=fixture.CATALOGUE)
    body = (out / "data" / "sie" / f"{run_id}.json").read_text()
    sie = json.loads(body)
    assert sie["calls"] == 1 and sie["source"] == "sie_usage.jsonl"
    assert str(tmp_path) not in body and "~/" not in body


def test_clean_hides_phone_and_gstin_and_paths(tmp_path):
    root = tmp_path / "repo"
    s = (f"{root}/bench/cache/wt-abc123/world/scenarios/x/inputs/L1.pdf GSTIN: 27AAJPV4043H1Z6 | "
         "Phone: +91 98 2255 0147")
    c = export._clean({"a": [s]}, root)["a"][0]
    assert c.startswith("world/scenarios/x/inputs/L1.pdf")
    assert "27AAJPV4043H1Z6" not in c and "2255" not in c and export.HIDDEN in c
