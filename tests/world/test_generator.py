import json

from molbhav.world.generate import generate


def test_generator_deterministic_and_labels_match_text(tmp_path):
    a = generate(3, 8, tmp_path / "a")
    b = generate(3, 8, tmp_path / "b")
    assert a == b
    n_text = 0
    for sid in a:
        la = (tmp_path / "a" / sid / "labels.json").read_text()
        assert la == (tmp_path / "b" / sid / "labels.json").read_text()
        for lab in json.loads(la):
            assert (tmp_path / "a" / sid / "inputs" / lab["file"]).exists()
            if lab["kind"] == "text":
                n_text += 1
                txt = (tmp_path / "a" / sid / "inputs" / lab["file"]).read_text()
                assert lab["lines"][0]["raw_item"] in txt
    assert n_text > 0
