import shutil
import subprocess

import pytest

from molbhav.sie import owner_voice


class FakeSie:
    def __init__(self, text):
        self.text, self.calls = text, []

    def extract_item(self, model, item, options=None, tag=None, **kw):
        self.calls.append((model, item["audio"]["format"], options, tag))
        return {"data": {"text": self.text}}


def test_transcribe_passes_the_language_and_flags_numbers():
    s = FakeSie("मला दोन टन बारा एमएम सळई हवी, चार्शे तेरा रुपये")
    v = owner_voice.transcribe(b"x", "wav", lang="mr", client=s)
    assert (
        s.calls[0][2]["language"] == "mr"
        and s.calls[0][1] == "wav"
        and s.calls[0][3] == "owner-voice"
    )
    assert v.lang == "mr" and v.read_by == owner_voice.WHISPER
    vals = {n["value"]: n["fuzzy"] for n in v.numbers}
    assert vals[413.0] is True and 2.0 in vals and 12.0 in vals


def test_no_language_chosen_means_whisper_detects():
    s = FakeSie("I need 2 tonne of 12 mm TMT bars by Friday")
    v = owner_voice.transcribe(b"x", "ogg", client=s)
    assert "language" not in s.calls[0][2] and v.lang == "en"


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")
def test_webm_is_converted_to_wav_before_whisper(tmp_path):
    src = tmp_path / "t.wav"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=0.3",
            str(src),
        ],
        check=True,
    )
    webm = tmp_path / "t.webm"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), str(webm)], check=True)
    s = FakeSie("ok")
    v = owner_voice.transcribe(webm.read_bytes(), "webm", client=s)
    assert s.calls[0][1] == "wav" and v.convert_s >= 0
