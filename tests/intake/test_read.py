from molbhav.contracts import InboundMessage
from molbhav.intake import read_ex
from molbhav.intake.read import plain_text


class Fake:
    def __init__(self, replies):
        self.replies, self.calls = replies, []

    def extract_item(self, model, item, options=None, tag=None, **kw):
        self.calls.append((model, options))
        return self.replies.pop(0)


def msg(kind, path=None, text=None):
    return InboundMessage(
        "m1", "t1", "s1", "2026-12-02T10:00:00", kind, raw_path=path, raw_text=text
    )


def test_text_as_is():
    m, f = read_ex(msg("text", text="bhai rate 58 kilo hai"))
    assert m.read_by == "as_is" and m.lang == "hinglish" and f == []


def test_voice(tmp_path):
    p = tmp_path / "a.wav"
    p.write_bytes(b"x")
    c = Fake(
        [
            {
                "data": {
                    "text": "रेट 58 रुपये किलो है",
                    "language": "hindi",
                    "segments": [{"text": "x", "avg_logprob": -0.1}],
                }
            }
        ]
    )
    m, f = read_ex(msg("voice", str(p)), c)
    assert m.read_by == "sie_whisper" and m.lang == "hi" and m.read_confidence > 0.8
    assert [x.text for x in f] == ["58"] and not f[0].low_confidence


def test_photo_falls_back_to_docling(tmp_path):
    p = tmp_path / "a.png"
    p.write_bytes(b"x")
    c = Fake([{"entities": []}, {"data": {"text": "भाव ५८/- किलो"}}])
    m, f = read_ex(msg("photo", str(p)), c)
    assert m.read_by == "sie_docling" and f[0].text == "५८" and f[0].low_confidence


def test_scanned_pdf_uses_ocr_profile(tmp_path):
    p = tmp_path / "a.pdf"
    p.write_bytes(b"x")
    c = Fake([{"data": {"text": ""}}, {"data": {"text": "Rate Rs 58500 per tonne"}}])
    _m, f = read_ex(msg("pdf", str(p)), c)
    assert c.calls[1][1] == {"profile": "ocr"} and f and f[0].source == "pdf_scan"


def test_born_digital_pdf_no_flags(tmp_path):
    p = tmp_path / "a.pdf"
    p.write_bytes(b"x")
    m, f = read_ex(
        msg("pdf", str(p)), Fake([{"data": {"text": "Rate: Rs 58,500 per tonne + GST"}}])
    )
    assert f == [] and m.read_confidence == 1.0


def test_plain_text_table():
    assert plain_text("<tr><td>12 mm</td><td>58</td></tr>") == "12 mm 58"


def test_cache_skips_second_model_call(tmp_path, monkeypatch):
    monkeypatch.setenv("MOLBHAV_READ_CACHE", str(tmp_path / "c"))
    p = tmp_path / "a.wav"
    p.write_bytes(b"audio-bytes")
    c = Fake([{"data": {"text": "रेट 58 रुपये", "language": "hindi"}}])
    m1, _ = read_ex(msg("voice", str(p)), c)
    m2, f2 = read_ex(msg("voice", str(p)), c)  # Fake would raise IndexError on a 2nd call
    assert m2.text == m1.text and len(c.calls) == 1 and f2[0].text == "58"


def test_strict_mode_cache_miss_is_an_error(tmp_path, monkeypatch):
    import pytest

    from molbhav.intake import ReadCacheMiss

    monkeypatch.setenv("MOLBHAV_READ_STRICT", "1")
    p = tmp_path / "a.wav"
    p.write_bytes(b"never-read")
    c = Fake([])
    with pytest.raises(ReadCacheMiss):
        read_ex(msg("voice", str(p)), c)
    assert c.calls == []


def test_lang_hint_breaks_hindi_marathi_tie(tmp_path):
    p = tmp_path / "a.wav"
    p.write_bytes(b"x")
    c = Fake([{"data": {"text": "रेट 58 रुपये किलो"}}])  # no marker words either way
    m, _ = read_ex(msg("voice", str(p)), c, lang_hint="mr")
    assert m.lang == "mr"


def test_strict_mode_allows_sim_out_live_reads(tmp_path, monkeypatch):
    sim = tmp_path / "sim_out"
    sim.mkdir()
    monkeypatch.setenv("MOLBHAV_READ_STRICT", "1")
    monkeypatch.setenv("MOLBHAV_SIM_OUT", str(sim))
    ok = sim / "a.wav"
    ok.write_bytes(b"x")
    other = tmp_path / "world_a.wav"
    other.write_bytes(b"y")
    c = Fake([{"data": {"text": "रेट 58"}}])
    m, _ = read_ex(msg("voice", str(ok)), c)
    assert m.text == "रेट 58" and len(c.calls) == 1
    import pytest

    from molbhav.intake import ReadCacheMiss

    with pytest.raises(ReadCacheMiss):
        read_ex(msg("voice", str(other)), c)


def test_cache_hit_is_recorded_with_original_model(tmp_path, monkeypatch):
    import json

    from molbhav.sie import client

    monkeypatch.setenv("MOLBHAV_READ_CACHE", str(tmp_path / "c"))
    monkeypatch.setattr(client, "USAGE_PATH", tmp_path / "u.jsonl")
    p = tmp_path / "a.wav"
    p.write_bytes(b"audio")
    c = Fake([{"data": {"text": "रेट 58"}}])
    read_ex(msg("voice", str(p)), c)
    read_ex(msg("voice", str(p)), c)
    recs = [json.loads(ln) for ln in (tmp_path / "u.jsonl").read_text().splitlines()]
    assert len(recs) == 1 and recs[0]["cached"] is True
    assert recs[0]["model"] == "openai/whisper-large-v3-turbo" and recs[0]["input"] == "voice"


def test_marathi_hint_uses_whisper_language_and_separate_cache_key(tmp_path, monkeypatch):
    monkeypatch.setenv("MOLBHAV_READ_CACHE", str(tmp_path / "c"))
    p = tmp_path / "a.wav"
    p.write_bytes(b"audio")
    c = Fake([{"data": {"text": "रेट 58"}}, {"data": {"text": "रेट ५८"}}])
    read_ex(msg("voice", str(p)), c)  # plain
    m, _ = read_ex(msg("voice", str(p)), c, lang_hint="mr")  # not served by the plain cache entry
    assert (
        len(c.calls) == 2 and c.calls[1][1]["language"] == "mr" and "language" not in c.calls[0][1]
    )
    assert m.text == "रेट ५८"
    read_ex(msg("voice", str(p)), c, lang_hint="mr")  # now cached
    assert len(c.calls) == 2
