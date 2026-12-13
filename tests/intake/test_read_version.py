import json
import sys

import pytest

from molbhav.intake import read  # noqa: F401  (the package exports a function named read; use the module below)

R = sys.modules["molbhav.intake.read"]


@pytest.fixture(autouse=True)
def _fresh():
    R.read_version.cache_clear()
    yield
    R.read_version.cache_clear()


def test_the_version_is_derived_and_changes_with_the_reader(monkeypatch):
    v = R.read_version()
    assert v.startswith("auto-") and R.read_version() == v
    monkeypatch.setattr(R, "WHISPER", "openai/whisper-large-v4")  # a reading model changed
    R.read_version.cache_clear()
    assert R.read_version() != v
    monkeypatch.undo()
    R.read_version.cache_clear()
    monkeypatch.setattr(R, "MIN_PDF_TEXT_CHARS", 99)  # a reading option changed
    assert R.read_version() != v


def test_a_changed_reader_function_changes_every_cache_key(monkeypatch, tmp_path):
    f = tmp_path / "slip.jpg"
    f.write_bytes(b"x")
    k1 = R.cache_key(f, "photo")
    monkeypatch.setattr(R, "_pdf_page_ocr", lambda: True)  # different source text than the real function
    R.read_version.cache_clear()
    assert R.cache_key(f, "photo") != k1


def test_legacy_reads_serve_outside_strict_mode_only(monkeypatch, tmp_path):
    f = tmp_path / "slip.jpg"
    f.write_bytes(b"x")
    monkeypatch.setenv("MOLBHAV_READ_CACHE", str(tmp_path / "cache"))
    (tmp_path / "cache").mkdir()
    legacy = R._key(f, "photo", "", R.LEGACY_VERSION)
    (tmp_path / "cache" / f"{legacy}.json").write_text(json.dumps({"text": "old read"}))
    key = R.cache_key(f, "photo")
    assert key != legacy
    monkeypatch.delenv("MOLBHAV_READ_STRICT", raising=False)
    assert R._cache_get(key) == {"text": "old read"}  # dev scripts and the replay still read the old cache
    monkeypatch.setenv("MOLBHAV_READ_STRICT", "1")
    assert R._cache_get(key) is None  # strict (run, eval, h2): only reads made by the current reader
    monkeypatch.setenv("MOLBHAV_READ_LEGACY", "on")
    assert R._cache_get(key) == {"text": "old read"}
