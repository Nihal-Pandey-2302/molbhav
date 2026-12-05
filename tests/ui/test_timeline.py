"""The video's timeline: sentences filled from files, caption cues, and times computed from the audio clips."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

from molbhav.ui import timeline as T

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "demo"))
import asr

VOICE = {"engine": "x", "gap_s": 0.35, "scene_gap_s": 0.95, "scene_in_s": 0.5, "lead_s": 0.7, "tail_s": 1.4, "cue_lead_s": 0.2}


def _bd(beats, scenes=("one",)):
    return {"voice": VOICE, "target_s": [0, 100], "scenes": [{"id": s, "kind": "intro", "chapter": f"Chapter {s}"} for s in scenes],
            "beats": [{"id": f"{sc}-{i:02d}", "scene": sc, "text": text, "say": text, "gap": None, "sie": None,
                       "shots": shots or [{}]} for i, (sc, text, shots) in enumerate(beats, 1)]}


# ---------------------------------------------------------------- captions

def test_short_sentence_is_one_cue_of_one_line():
    assert T.split_caption("Molbhav closed 29.") == [["Molbhav closed 29."]]


def test_two_lines_never_wider_than_the_limit_and_no_word_lost():
    text = "Every week, a small contractor in Pune buys steel and cement the way so many Indian businesses do: over WhatsApp."
    cues = T.split_caption(text)
    assert len(cues) == 1 and len(cues[0]) == 2
    assert all(len(line) <= T.WIDTH for line in cues[0])
    assert " ".join(cues[0]) == text


def test_long_sentence_becomes_consecutive_cues_cut_at_clauses():
    text = ("It reads every reply, works out the true landed cost, and bargains in the supplier's own language, "
            "inside limits the owner sets.")
    cues = T.split_caption(text)
    assert len(cues) == 2
    assert all(len(c) <= 2 and all(len(line) <= T.WIDTH for line in c) for c in cues)
    assert " ".join(" ".join(c) for c in cues) == text
    assert " ".join(cues[0]).endswith(",")  # the cut is at a clause boundary


def test_no_break_inside_a_quotation_or_after_a_number():
    lines = T.split_caption("Then two models match '12 sutta saria' against the whole catalogue of the owner.")[0]
    assert any("'12 sutta saria'" in line for line in lines)
    lines = T.split_caption("Eight rounds later there's a deal at 1.23 lakh rupees: 1,298 rupees under the best first quote.")[0]
    assert not re.search(r"[\d.,]+$", lines[0]) or lines[0].endswith(":")


# ---------------------------------------------------------------- times from the clips

def test_beats_follow_the_clips_and_nothing_is_stretched():
    bd = _bd([("one", "First sentence here.", None), ("one", "Second one.", None), ("two", "A new scene starts.", None)],
             scenes=("one", "two"))
    clips = {"one-01": {"dur": 2.0, "pauses": []}, "one-02": {"dur": 1.5, "pauses": []}, "two-03": {"dur": 3.0, "pauses": []}}
    tl = T.schedule(bd, clips)
    b1, b2, b3 = tl["beats"]
    assert (b1["start"], b1["end"]) == (0.7, 2.7)                       # lead, then exactly the clip
    assert (b2["start"], b2["end"]) == (3.05, 4.55)                     # previous end + gap
    assert (b3["start"], b3["end"]) == (5.5, 8.5)                       # previous end + scene gap
    assert [b["end"] - b["start"] for b in tl["beats"]] == pytest.approx([2.0, 1.5, 3.0])
    # the caption is on screen exactly while its sentence is spoken
    assert [(c["start"], c["end"]) for c in tl["captions"]] == [(0.7, 2.7), (3.05, 4.55), (5.5, 8.5)]
    assert [c["lines"] for c in tl["captions"]] == [["First sentence here."], ["Second one."], ["A new scene starts."]]
    # the second scene's picture starts scene_in_s before its first word; the video ends tail_s after the last
    assert tl["scenes"][1]["start"] == 5.0 and tl["scenes"][0]["end"] == 5.0
    assert tl["total_s"] == pytest.approx(9.9) and tl["frames"] == 297
    assert tl["chapters"] == [{"at": "0:00", "seconds": 0, "title": "Chapter one"}, {"at": "0:05", "seconds": 5, "title": "Chapter two"}]
    assert tl["in_target"]


def test_a_reading_kept_as_one_take_puts_every_beat_where_it_was_said():
    bd = _bd([("one", "First sentence here.", None), ("one", "Second one.", None), ("two", "A new scene starts.", None)],
             scenes=("one", "two"))
    # the reader's own gaps: 0.2 s inside the scene, 0.6 s before the new scene; the storyboard's gaps play no part
    clips = {"one-01": {"dur": 2.0, "pauses": [], "at": 0.7}, "one-02": {"dur": 1.5, "pauses": [], "at": 2.9},
             "two-03": {"dur": 3.0, "pauses": [], "at": 5.0}}
    tl = T.schedule(bd, clips)
    assert [(b["start"], b["end"]) for b in tl["beats"]] == [(0.7, 2.7), (2.9, 4.4), (5.0, 8.0)]
    assert [(c["start"], c["end"]) for c in tl["captions"]] == [(0.7, 2.7), (2.9, 4.4), (5.0, 8.0)]
    # the gap before the new scene is shorter than twice scene_in_s: the picture changes halfway through it
    assert tl["scenes"][1]["start"] == tl["scenes"][0]["end"] == 4.7
    assert tl["total_s"] == pytest.approx(9.4)
    # a longer gap: scene_in_s before the voice, as with an engine's voice
    clips["two-03"]["at"] = 6.4
    assert T.schedule(bd, clips)["scenes"][1]["start"] == 5.9
    # a sentence cannot start before the one before it has ended
    clips["one-02"]["at"] = 2.5
    with pytest.raises(SystemExit, match="before the sentence before it ends"):
        T.schedule(bd, clips)


def test_cues_of_a_split_sentence_share_its_time_without_gaps():
    text = ("It reads every reply, works out the true landed cost, and bargains in the supplier's own language, "
            "inside limits the owner sets.")
    tl = T.schedule(_bd([("one", text, None)]), {"one-01": {"dur": 8.0, "pauses": [[3.2, 3.5]]}})
    a, b = tl["beats"][0]["cues"]
    assert a["start"] == 0.7 and b["end"] == 8.7 and a["end"] == b["start"]
    assert 0.7 < a["end"] < 8.7
    assert a["end"] == pytest.approx(0.7 + 3.5)  # moved to the end of the pause the voice makes there


def test_shot_tied_to_a_word_uses_the_time_the_word_was_heard():
    text = "The quotes come back as Hinglish texts, Marathi voice notes, and PDFs."
    shots = [{}, {"at": "Marathi"}, {"at": "PDFs"}]
    heard = [[0, 0.0], [text.index("Hinglish"), 1.1], [text.index("Marathi"), 2.0], [text.index("voice"), 2.5]]
    tl = T.schedule(_bd([("one", text, shots)]), {"one-01": {"dur": 5.0, "pauses": [], "anchors": heard}})
    s1, s2, s3 = tl["beats"][0]["shots"]
    assert s1["start"] == 0.7 and s1["end"] == s2["start"]
    assert s2["start"] == pytest.approx(0.7 + 2.0 - 0.2) and s2["placed"] == "heard"
    # "PDFs" was not recognised: placed between the nearest heard word and the end of the clip
    assert s3["placed"] == "between heard words" and 0.7 + 2.5 < s3["start"] < 0.7 + 5.0
    assert s3["end"] == 5.7


def test_without_heard_words_a_shot_is_placed_by_share_of_the_sentence():
    text = "One two three four five six seven eight."
    tl = T.schedule(_bd([("one", text, [{}, {"at": "five"}])]), {"one-01": {"dur": 4.0, "pauses": []}})
    s2 = tl["beats"][0]["shots"][1]
    assert s2["placed"] == "estimated" and 0.7 + 1.2 < s2["start"] < 0.7 + 2.4


def test_place_between_anchors():
    text = "alpha beta gamma delta"
    assert T.place(4.0, text, text.index("gamma"), [], anchors=[[0, 0.0], [text.index("gamma"), 2.5]]) == 2.5
    t = T.place(4.0, text, text.index("beta"), [], anchors=[[0, 0.0], [text.index("gamma"), 2.0]])
    assert 0.5 < t < 1.5


def test_srt_and_narration_table():
    tl = T.schedule(_bd([("one", "First sentence here.", None)]), {"one-01": {"dur": 2.0, "pauses": []}})
    assert T.srt(tl) == "1\n00:00:00,700 --> 00:00:02,700\nFirst sentence here.\n"
    assert T.vtt(tl).startswith("WEBVTT\n\n00:00:00.700 --> 00:00:02.700\nFirst sentence here.")
    assert "| one-01 | 0:00.7 | 0:02.7 | First sentence here. |" in T.narration_md(tl)


# ---------------------------------------------------------------- sentences from files

def test_fill_is_strict_and_the_voice_may_say_a_value_differently():
    f = {"x": "SS,400", "x__say": "S S 400", "n": 3}
    assert T.fill("reads {x} in {n}", f) == "reads SS,400 in 3"
    assert T.fill("reads {x} in {n}", f, say=True) == "reads S S 400 in 3"
    assert T.fill({"a": ["{n}"]}, f) == {"a": ["3"]}
    with pytest.raises(SystemExit):
        T.fill("{missing}", f)


def test_money_is_formatted_in_code():
    assert T.lakh(122658) == "1.23 lakh rupees" and T.lakh(208500) == "2.09 lakh rupees"
    assert T.inr(122658) == "₹1,22,658" and T.inr(61329.0) == "₹61,329" and T.inr(64120.46) == "₹64,120.46"
    assert T.rupees(1298.0) == "1,298 rupees"


def test_respell_whole_words_only():
    assert T.respell("SIE and PaddleOCR read it; OCR too.", {"SIE": "S-I-E", "OCR": "O-C-R", "PaddleOCR": "Paddle O-C-R"}) == \
        "S-I-E and Paddle O-C-R read it; O-C-R too."


def test_storyboard_problems_are_reported(tmp_path):
    sb = {"voice": {"engine": "x"}, "scenes": [{"id": "a", "kind": "intro", "beats": [
        {"say": "One two.", "sie": "nope", "shots": [{}, {}, {"at": "three"}]}]}]}
    p = tmp_path / "sb.json"
    p.write_text(json.dumps(sb))
    with pytest.raises(SystemExit) as e:
        T.board(p)
    msg = str(e.value)
    assert "unknown SIE tag 'nope'" in msg and "shot 2 needs an `at` word" in msg and "'three' is not in the sentence" in msg


# ---------------------------------------------------------------- the real storyboard

@pytest.fixture(scope="module")
def board():
    return T.board(ROOT / "demo" / "storyboard.json")


def test_real_storyboard_fills_and_every_cue_fits(board):
    assert [s["id"] for s in board["scenes"]] == ["intro", "sie", "case1", "case2", "case3", "case4", "case5", "measured", "outro"]
    for b in board["beats"]:
        assert "{" not in b["text"] and "{" not in b["say"]
        for cue in T.split_caption(b["text"]):
            assert 1 <= len(cue) <= 2 and all(len(line) <= T.WIDTH for line in cue), b["id"]
        for sh in b["shots"]:
            assert sh["hl"] and sh.get("expect"), f"{b['id']}: every shot points at something and says what must be there"


def test_real_storyboard_numbers_come_from_the_run_files(board):
    by = {b["id"]: b["text"] for b in board["beats"]}
    run = json.loads((ROOT / "bench/results/final-demo1/demo1-hinglish-tmt-counter/run.json").read_text())
    saving = round(run["best_first_quote_total"] - run["landed_total"])
    assert f"{saving:,} rupees under the best first quote" in by["case1-05"]
    g3 = json.loads((ROOT / "bench/results/g3-full/summary.json").read_text())["by_config"]["full"]
    assert by["measured-02"] == f"Molbhav closed {g3['deals']}."
    assert f"caught {g3['unsupported_claims']} statements" in by["measured-06"]


def test_a_persons_reading_never_changes_a_caption():
    """`read` is how the author worded a sentence when speaking: it is used to find the sentence in the recording,
    and the caption stays the scripted sentence with every voice engine."""
    sb = ROOT / "demo" / "storyboard.json"
    person, engine = T.board(sb, engine="recording"), T.board(sb, engine="kokoro")
    assert [b["text"] for b in person["beats"]] == [b["text"] for b in engine["beats"]]
    reworded = [b for b in person["beats"] if b["said"] != b["text"]]
    assert reworded and all(b["said"] == b["text"] for b in engine["beats"])
    by = {b["id"]: b for b in person["beats"]}
    assert by["case1-01"]["text"].startswith("Case one.") and by["case1-01"]["said"].startswith("Now case one.")
    # and the timeline's captions are the scripted text, while it remembers what was said
    clips = {b["id"]: {"dur": 3.0} for b in person["beats"]}
    tl = T.schedule(person, clips)
    assert " ".join(" ".join(c["lines"]) for c in tl["captions"]) == " ".join(b["text"] for b in engine["beats"])
    assert {b["id"] for b in tl["beats"] if b.get("said")} == {b["id"] for b in reworded}


def test_committed_captions_and_narration_are_the_storyboards_sentences(board):
    srt = (ROOT / "demo" / "captions.srt").read_text()
    cues = [" ".join(block.split("\n")[2:]) for block in srt.strip().split("\n\n")]
    assert " ".join(cues) == " ".join(b["text"] for b in board["beats"]), "run demo/build.py"
    table = (ROOT / "demo" / "narration.md").read_text()
    for b in board["beats"]:
        assert f"| {b['id']} |" in table and b["text"] in table


# ---------------------------------------------------------------- heard words against a script

def test_units_numbers_and_initialisms():
    assert asr.units("55,400") == ["fifty", "five", "thousand", "four", "hundred"]
    assert asr.units("1.23") == ["one", "point", "two", "three"]
    assert asr.units("100%") == ["one", "hundred", "percent"]
    assert asr.units("SIE,") == asr.units("S-I-E") == ["s", "i", "e"]
    assert asr.units("PaddleOCR") == ["paddle", "o", "c", "r"]
    assert asr.units("doesn't") == ["doesnt"]


def test_match_gives_each_word_its_time_and_tolerates_a_respelling():
    text = "Molbhav closed 29."
    heard = [{"w": "Mulbhav", "s": 0.1, "e": 0.6}, {"w": "closed", "s": 0.7, "e": 1.0}, {"w": "twenty-nine.", "s": 1.1, "e": 1.6}]
    m = asr.match(text, heard)
    assert [(t["text"], t["kind"], t["s"]) for t in m] == [("Molbhav", "close", 0.1), ("closed", "same", 0.7), ("29", "same", 1.1)]
    assert asr.anchors(text, heard) == [[0, 0.1], [8, 0.7], [15, 1.1]]


def test_a_missed_word_has_no_time_and_does_not_shift_the_others():
    text = "It asks, in Marathi, for the rate in writing."
    heard = [{"w": "It", "s": 0.0, "e": 0.1}, {"w": "asks", "s": 0.2, "e": 0.5}, {"w": "in", "s": 0.6, "e": 0.7},
             {"w": "for", "s": 1.4, "e": 1.5}, {"w": "the", "s": 1.5, "e": 1.6}, {"w": "rate", "s": 1.6, "e": 1.9},
             {"w": "in", "s": 1.9, "e": 2.0}, {"w": "writing.", "s": 2.0, "e": 2.4}]
    m = {t["i"]: t for t in asr.match(text, heard)}
    assert m[text.index("Marathi")]["s"] is None and m[text.index("Marathi")]["kind"] == "missing"
    assert m[text.index("for")]["s"] == 1.4 and m[text.index("writing")]["s"] == 2.0
