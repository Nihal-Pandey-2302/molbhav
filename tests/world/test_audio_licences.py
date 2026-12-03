"""world/AUDIO-LICENCES.md lists every audio file in git with a known licence, and is up to date."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from molbhav.world import audio_licences as al

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.skipif(shutil.which("git") is None, reason="needs git")
def test_every_tracked_audio_file_listed_with_known_licence():
    clips = al.collect(ROOT)
    assert [c.path for c in clips] == al.tracked_audio(ROOT)
    assert clips, "no audio files found in git"
    assert not [c.path for c in clips if c.licence == al.UNKNOWN]
    md = (ROOT / al.OUT).read_text()
    assert md == al.render_md(clips), "world/AUDIO-LICENCES.md is stale: run `molbhav world audio-licences`"


def test_resolution_rules(tmp_path):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    inp = tmp_path / "world/scenarios/x/inputs"
    inp.mkdir(parents=True)
    (tmp_path / "world/voice_scripts").mkdir(parents=True)
    for name in ("a.ogg", "b.ogg", "c.ogg", "d.ogg", "e.ogg"):
        (inp / name).write_bytes(name.encode())
    (tmp_path / "world/scenarios/x/labels.json").write_text(json.dumps([
        {"file": "a.ogg", "lang": "hi", "synthetic": True,
         "tts": {"engine": "piper", "model": "hi_IN-pratham-medium", "speaker_id": None}},
        {"file": "b.ogg", "lang": "mr", "synthetic": True},
        {"file": "e.ogg", "lang": "mr"},
    ]))
    (tmp_path / "world/voice_scripts/c.mr.txt").write_text("x\n")
    (inp / "f.ogg").symlink_to("a.ogg")  # relative link: described by its target
    (inp / "g.ogg").symlink_to("/elsewhere/world/scenarios/x/inputs/b.ogg")  # absolute, other checkout
    (inp / "h.ogg").symlink_to("missing.ogg")  # broken: reported, not raised
    media = tmp_path / "docs/site/media"
    media.mkdir(parents=True)
    (media / "run-a.ogg").write_bytes(b"a.ogg")  # replay copy of a tracked input
    (media / "run-S01-r1.ogg").write_bytes(b"sim reply")  # replay copy of a simulator reply
    (tmp_path / "docs/site/data/view").mkdir(parents=True)
    (tmp_path / "docs/site/data/view/run.json").write_text(json.dumps({"threads": [{"messages": [
        {"supplier_id": "S01", "kind": "voice", "raw_path": "bench/sim_out/x/S01-r1.ogg",
         "media_url": "media/run-S01-r1.ogg"}]}]}))
    (tmp_path / "world/suppliers.json").write_text(json.dumps([{"supplier_id": "S01", "lang": "mr"}]))
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    got = {Path(c.path).name: c for c in al.collect(tmp_path)}
    assert got["a.ogg"].licence == "CC BY-NC-SA 4.0"
    assert (got["b.ogg"].voice, got["b.ogg"].licence) == ("mr_IN-google-medium", "CC BY-SA 4.0")
    assert (got["c.ogg"].lang, got["c.ogg"].licence) == ("mr", "CC BY-SA 4.0")
    assert got["d.ogg"].licence == al.UNKNOWN  # no label, no script: never guessed
    assert got["e.ogg"].licence == al.UNKNOWN  # label without tts and not marked synthetic
    assert (got["f.ogg"].voice, got["f.ogg"].sha) == (got["a.ogg"].voice, got["a.ogg"].sha)
    assert got["g.ogg"].voice == "mr_IN-google-medium"
    assert got["h.ogg"].licence == al.UNKNOWN
    assert got["run-a.ogg"].licence == "CC BY-NC-SA 4.0"
    assert "byte-identical" in got["run-a.ogg"].evidence
    assert (got["run-S01-r1.ogg"].voice, got["run-S01-r1.ogg"].licence) == ("mr_IN-google-medium", "CC BY-SA 4.0")
