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


def test_export_leaves_out_non_commercial_audio(tmp_path):
    import hashlib
    import sqlite3

    runs = tmp_path / "results" / "run-a" / "scn"
    runs.mkdir(parents=True)
    run_id = fixture.build(runs / "run.db")
    nc, sa = tmp_path / "nc.ogg", tmp_path / "sa.ogg"
    nc.write_bytes(b"hindi clip")
    sa.write_bytes(b"marathi clip")
    h = {p: hashlib.sha256(p.read_bytes()).hexdigest()[:12] for p in (nc, sa)}
    (tmp_path / "world").mkdir()
    (tmp_path / "world" / "AUDIO-LICENCES.md").write_text(
        "| Path | Language | Engine | Voice | Licence | sha256 | Origin evidence |\n|---|---|---|---|---|---|---|\n"
        f"| `nc.ogg` | hi | Piper | hi_IN-pratham-medium | CC BY-NC-SA 4.0 | {h[nc]} | x |\n"
        f"| `sa.ogg` | mr | Piper | mr_IN-google-medium | CC BY-SA 4.0 | {h[sa]} | x |\n")
    c = sqlite3.connect(runs / "run.db")
    rows = c.execute("select msg_id, body from messages where direction='in' order by id limit 2").fetchall()
    ids = [r[0] for r in rows]
    for (mid, body), p in zip(rows, (nc, sa)):
        c.execute("update messages set body=? where msg_id=?",
                  (json.dumps(json.loads(body) | {"kind": "voice", "raw_path": str(p)}), mid))
    c.commit()
    c.close()
    out = tmp_path / "site"
    export.export(out, runs=[tmp_path / "results" / "run-a"], root=tmp_path,
                  buyer=fixture.BUYER, catalogue=fixture.CATALOGUE)
    v = json.loads((out / "data" / "view" / f"{run_id}.json").read_text())
    msgs = {m.get("msg_id"): m for t in v["threads"] for m in t["messages"]}
    assert msgs[ids[0]].get("media_withheld") == "CC BY-NC-SA 4.0" and not msgs[ids[0]].get("media_url")
    assert msgs[ids[1]].get("media_url") and not msgs[ids[1]].get("media_withheld")
    assert [p.name for p in (out / "media").iterdir()] == [f"{run_id}-sa.ogg"]
    assert "Marathi TTS" in json.loads((out / "data" / "runs.json").read_text())["credits"][0]
