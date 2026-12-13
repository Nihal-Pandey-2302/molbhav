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
