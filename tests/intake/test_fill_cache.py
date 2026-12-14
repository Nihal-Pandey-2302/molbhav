import json

from molbhav.intake.fill_cache import hinted_languages

SUPPLIERS = {"S02": "mr", "S06": "en", "S01": "hinglish"}


def test_supplier_suffix_in_the_file_name_gives_the_language(tmp_path):
    f = tmp_path / "stress" / "inputs" / "stress12-S02.ogg"
    f.parent.mkdir(parents=True)
    assert hinted_languages(f, SUPPLIERS) == {"mr"}
    g = tmp_path / "stress" / "inputs" / "stress12-S06.ogg"
    assert hinted_languages(g, SUPPLIERS) == {"en"}


def test_labelled_inputs_use_the_label_lang_and_the_manifest(tmp_path):
    d = tmp_path / "s00" / "inputs"
    d.mkdir(parents=True)
    (tmp_path / "s00" / "labels.json").write_text(
        json.dumps([{"msg_id": "L17", "file": "L17.ogg", "lang": "mr", "supplier_id": "S01"}])
    )
    (d / "manifest.json").write_text(
        json.dumps(
            [{"msg_id": "L17", "raw_path": "inputs/L17.ogg", "lang": "mr", "supplier_id": "S01"}]
        )
    )
    assert "mr" in hinted_languages(d / "L17.ogg", SUPPLIERS)


def test_holdout_labels_are_never_read(tmp_path):
    d = tmp_path / "bench" / "holdout" / "hx-000" / "inputs"
    d.mkdir(parents=True)
    (d.parent / "labels.json").write_text("not json: reading this would raise")
    assert hinted_languages(d / "hx-000-S02.ogg", SUPPLIERS) == {"mr"}
    assert hinted_languages(d / "hx-000.ogg", SUPPLIERS) == set()


def test_hinted_languages_reads_a_labels_dict_keyed_by_file(tmp_path):
    import json

    from molbhav.intake.fill_cache import hinted_languages

    scen = tmp_path / "scenarios" / "DRY"
    (scen / "inputs").mkdir(parents=True)
    f = scen / "inputs" / "voice_mr.wav"
    f.write_bytes(b"x")
    (scen / "labels.json").write_text(json.dumps({"voice_mr.wav": {"kind": "voice", "lang": "mr", "supplier_id": "S01"}}))
    assert "mr" in hinted_languages(f, {"S01": "hi"})


def _run_fill(tmp_path, monkeypatch, writes):
    """Run fill_cache.main on one fake photo with a stub reader; `writes` = whether the stub makes the new-key cache file."""
    import contextlib
    import types

    import pytest

    from molbhav.intake import fill_cache as fc
    from molbhav.intake.read import cache_key

    root = tmp_path / "scen" / "inputs"
    root.mkdir(parents=True)
    img = root / "a.jpg"
    img.write_bytes(b"x")
    cache = tmp_path / "cache"
    cache.mkdir()
    monkeypatch.setenv("MOLBHAV_READ_CACHE", str(cache))
    monkeypatch.setenv("MOLBHAV_READ_LEGACY", "on")  # the hostile environment: a fill must override it
    monkeypatch.chdir(tmp_path)
    (tmp_path / "world").mkdir()
    (tmp_path / "world" / "suppliers.json").write_text("[]")
    monkeypatch.setattr(fc, "exclusive", contextlib.nullcontext)
    monkeypatch.setattr(fc, "Sie", lambda **kw: None)
    seen = {}

    def fake_read(msg, s, lang_hint=None):
        seen["legacy"] = __import__("os").environ["MOLBHAV_READ_LEGACY"]
        if writes:
            (cache / f"{cache_key(img, 'photo', '')}.json").write_text("{}")
        return types.SimpleNamespace(read_by="x", lang="en", text="t"), []

    monkeypatch.setattr(fc, "read_ex", fake_read)
    with pytest.raises(SystemExit) as e:
        fc.main(["--no-restart", "--root", str(tmp_path / "scen")])
    return e.value.code, seen


def test_fill_forces_legacy_off_and_succeeds_when_a_new_key_file_is_written(tmp_path, monkeypatch):
    code, seen = _run_fill(tmp_path, monkeypatch, writes=True)
    assert code == 0 and seen["legacy"] == "off"


def test_fill_exits_non_zero_when_a_job_ends_without_a_new_key_file(tmp_path, monkeypatch):
    code, _ = _run_fill(tmp_path, monkeypatch, writes=False)
    assert code == 1


def _scenario(tmp_path):
    inp = tmp_path / "scen" / "inputs"
    inp.mkdir(parents=True)
    (inp / "a.jpg").write_bytes(b"jpg-bytes")
    (inp / "b.pdf").write_bytes(b"pdf-bytes")
    return tmp_path / "scen"


def test_route_variant_follows_the_mode(monkeypatch):
    from molbhav.intake.fill_cache import mode_env, route_variant

    for k in ("MOLBHAV_SIE_MODE", "SIE_SERVERLESS", "MOLBHAV_PDF_OCR", "SIE_SERVERLESS_SUBSTITUTES"):
        monkeypatch.delenv(k, raising=False)
    with mode_env("live"):
        assert route_variant("photo") == "ocr-serverless"
        assert route_variant("pdf") == "pdf-page-ocr"
        assert route_variant("voice", "mr") == "language=mr"
    with mode_env("local"):
        assert route_variant("photo") == ""
        assert route_variant("pdf") == ""
    import os

    assert os.environ.get("MOLBHAV_SIE_MODE") is None  # restored


def test_a_live_read_counts_as_present_in_live_mode_only(tmp_path, monkeypatch):
    import json

    from molbhav.intake.fill_cache import missing_jobs
    from molbhav.intake.read import cache_key

    for k in ("MOLBHAV_SIE_MODE", "SIE_SERVERLESS", "MOLBHAV_PDF_OCR", "SIE_SERVERLESS_SUBSTITUTES"):
        monkeypatch.delenv(k, raising=False)
    cache = tmp_path / "cache"
    cache.mkdir()
    monkeypatch.setenv("MOLBHAV_READ_CACHE", str(cache))
    monkeypatch.setenv("MOLBHAV_READ_LEGACY", "off")
    scen = _scenario(tmp_path)
    rec = json.dumps({"text": "x", "read_by": "sie_docling", "read_confidence": 1.0, "source": "pdf"})
    (cache / f"{cache_key(scen / 'inputs' / 'a.jpg', 'photo', 'ocr-serverless')}.json").write_text(rec)
    (cache / f"{cache_key(scen / 'inputs' / 'b.pdf', 'pdf', 'pdf-page-ocr')}.json").write_text(rec)
    assert missing_jobs([scen], "live") == []
    assert len(missing_jobs([scen], "local")) == 2  # the plain keys were never filled
