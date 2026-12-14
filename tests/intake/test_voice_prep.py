import shutil
import subprocess

import pytest

from molbhav.intake import voice_prep

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")


def _tone(path, fmt_args, secs=3):
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i", f"sine=f=300:d={secs}", *fmt_args], check=True)


def test_a_live_webm_without_duration_is_reencoded_and_measured(tmp_path):
    p = tmp_path / "note.webm"
    with p.open("wb") as fh:
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "sine=f=300:d=3", "-c:a", "libopus", "-f", "webm", "pipe:"], stdout=fh, check=True)
    assert voice_prep._header_duration(p) is None  # what the browser streams
    out, secs = voice_prep.prepare(p, "webm")
    assert out.suffix == ".ogg" and out.exists()
    assert 2.5 < secs < 3.5
    assert voice_prep._header_duration(out) is not None


def test_wav_and_ogg_with_a_duration_are_left_alone(tmp_path):
    w = tmp_path / "a.wav"
    _tone(w, [str(w)])
    assert voice_prep.prepare(w, "wav")[0] == w
    o = tmp_path / "a.ogg"
    _tone(o, ["-c:a", "libopus", str(o)])
    assert voice_prep.prepare(o, "ogg")[0] == o


def test_an_unusual_container_becomes_ogg_and_garbage_is_kept(tmp_path):
    a = tmp_path / "a.aac"
    _tone(a, ["-c:a", "aac", "-f", "adts", str(a)])
    out, secs = voice_prep.prepare(a, "unknown")
    assert out.suffix == ".ogg" and 2.5 < secs < 3.5
    g = tmp_path / "g.webm"
    g.write_bytes(b"not audio at all")
    assert voice_prep.prepare(g, "webm")[0] == g  # a failed conversion keeps the original
