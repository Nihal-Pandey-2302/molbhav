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


def test_clean_hides_phone_and_gstin_and_paths(tmp_path):
    root = tmp_path / "repo"
    s = (f"{root}/bench/cache/wt-abc123/world/scenarios/x/inputs/L1.pdf GSTIN: 27AAJPV4043H1Z6 | "
         "Phone: +91 98 2255 0147")
    c = export._clean({"a": [s]}, root)["a"][0]
    assert c.startswith("world/scenarios/x/inputs/L1.pdf")
    assert "27AAJPV4043H1Z6" not in c and "2255" not in c and export.HIDDEN in c
