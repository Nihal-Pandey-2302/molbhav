"""The `recording` voice engine's alignment: finding each line of the script in what a person actually said,
keeping the last complete take, and cutting by the words (demo/recording.py). No audio and no model here: the
logic runs on word lists, hand-made ones and one a recogniser heard in a synthetic recording
(tests/ui/fixtures/make_recording_fixture.py: a speech engine's render with a fumbled line, a line said twice,
a long pause inside a line and a line never said)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "demo"))
import asr
import recording as R

FIX = Path(__file__).resolve().parent / "fixtures" / "recording"


def heard(*phrases: str | float, dt: float = 0.3) -> list[dict]:
    """A word list as a recogniser gives it: every word `dt` long; a number among the phrases is a pause."""
    out, t = [], 0.0
    for p in phrases:
        if isinstance(p, (int, float)):
            t += p
            continue
        for w in p.split():
            out.append({"w": w, "s": round(t, 3), "e": round(t + dt - 0.05, 3)})
            t += dt
    return out


A = "The agent sends the enquiry to five suppliers."
B = "Four of them answer within the hour."
C = "Nothing is ordered until the owner approves."


def test_a_line_is_found_by_its_words_wherever_it_was_said():
    h = heard("okay let me start", 1.0, A, 0.8, B, 0.9, C)
    (t,) = R.find_takes(B, h)
    assert [w["w"] for w in h[t["a"]:t["b"] + 1]] == B.split()
    assert t["complete"] and t["share"] == 1.0 and t["extra"] == 0
    assert (t["s"], t["e"]) == (h[t["a"]]["s"], h[t["b"]]["e"])


def test_of_a_line_said_twice_the_last_complete_take_is_kept():
    h = heard(A, 0.8, B, 1.2, B, 0.9, C)
    takes = R.find_takes(B, h)
    assert len(takes) == 2 and all(t["complete"] for t in takes)
    take, verdict = R.choose(takes)
    assert verdict == "ok" and take is takes[1] and take["a"] == len(A.split()) + len(B.split())


def test_a_fumbled_start_is_left_out_and_the_whole_line_after_it_is_kept():
    h = heard("The agent sends the", 1.0, A, 0.8, B)
    takes = R.find_takes(A, h)
    take, verdict = R.choose(takes)
    assert verdict == "ok" and take["a"] == 4 and take["b"] == 4 + len(A.split()) - 1
    assert [t["complete"] for t in takes] == [True] or [t["complete"] for t in takes] == [False, True]


def test_a_complete_take_wins_over_a_later_partial_one():
    h = heard(A, 0.8, "The agent sends the enquiry to", 1.5, B)
    takes = R.find_takes(A, h)
    take, verdict = R.choose(takes)
    assert verdict == "ok" and (take["a"], take["b"]) == (0, len(A.split()) - 1)


def test_a_stumble_repeated_inside_a_line_is_not_a_clean_take():
    h = heard("The agent sends the enquiry sends the enquiry to five suppliers.", 0.8, B)
    take, verdict = R.choose(R.find_takes(A, h))
    assert verdict in ("check", "misread") and not take["exact"]  # never 'ok': the report shows what was heard


def test_a_word_heard_differently_is_flagged_for_a_look_but_the_take_is_kept():
    h = heard("The agent sends the inquiry to five surprises.", 0.8, B)  # inquiry: sounds alike; surprises: does not
    take, verdict = R.choose(R.find_takes("The agent sends the enquiry to five suppliers today.", h))
    assert verdict == "misread"  # the last word is not there
    take, verdict = R.choose(R.find_takes("The agent then sends the enquiry to five more suppliers.", heard(
        "The agent then sends the inquiry to five mower suppliers.")))
    assert verdict == "check" and take["complete"] and not take["exact"] and take["share"] == 0.9
    assert R.choose(R.find_takes(A, heard("The agent sends the inquiry and to five suppliers.")))[1] == "ok"  # "and" is not counted


def test_a_line_with_words_left_out_is_reported_as_misread_and_one_never_said_as_missing():
    h = heard("The agent sends the enquiry to suppliers", 0.8, C)  # "five" left out, and the last word... is there
    take, verdict = R.choose(R.find_takes("The agent sends the enquiry to five different suppliers every day.", h))
    assert verdict == "misread" and 0.6 <= take["share"] < 0.85
    assert R.choose(R.find_takes(B, h)) == (None, "missing")


def test_numbers_and_initialisms_are_compared_as_they_sound():
    line = "The OCR reads 55,400 as S S four hundred, and SIE handles 417 calls."
    h = heard("the O-C-R reads fifty-five thousand four hundred as SS 400 and S.I.E. handles four hundred and seventeen calls")
    (t,) = R.find_takes(line, h)
    assert t["complete"] and t["a"] == 0 and t["b"] == len(h) - 1 and t["extra"] <= 1  # "and" in 417


def test_a_name_the_recogniser_splits_is_cut_with_the_line():
    line = "Molbhav buys for a small business owner."
    h = heard(B, 1.0, "Mol Bhav buys for a small business owner.", 1.0, C)
    soft = frozenset(asr.units("Molbhav"))
    (t,) = R.find_takes(line, h, soft)
    assert t["complete"] and not t["first_heard"]
    first = len(B.split())
    a, b = R.widen(t, h, taken=set(range(first)))
    assert h[a]["w"] == "Mol" and h[b]["w"] == "owner."
    # a word of the previous line is never pulled in, however close it was said
    h2 = heard(B, "Bhav buys for a small business owner.")
    (t2,) = R.find_takes(line, h2, soft)
    assert R.widen(t2, h2, taken=set(range(first)))[0] == first


def test_two_lines_that_share_a_phrase_do_not_get_the_same_stretch():
    one, two = "The owner approves the order.", "The owner approves the order and the supplier is told."
    h = heard(one, 1.0, B, 1.0, two)
    takes = {"one": [t | {"file": 0} for t in R.find_takes(one, h)], "two": [t | {"file": 0} for t in R.find_takes(two, h)]}
    assert len(takes["one"]) == 2  # `one` is also heard inside `two`, later: the take it would choose on its own
    got = R.assign(takes)
    assert got["one"][1] == got["two"][1] == "ok"
    assert (got["one"][0]["a"], got["one"][0]["b"]) == (0, 4)
    assert got["two"][0]["a"] == 5 + len(B.split()) and got["two"][0]["b"] == len(h) - 1


def test_a_line_the_recogniser_garbled_is_placed_between_its_neighbours_and_flagged():
    line = "Barah sutta saria, Fe 500 D, kitne ka doge?"
    h = heard(A, 0.9, "Bara soota sorry a fee 500 D kitne ka dogay", 0.9, B)
    order = ["a", "x", "b"]
    texts = {"a": A, "x": line, "b": B}
    chosen = R.assign({k: [t | {"file": 0} for t in R.find_takes(v, h)] for k, v in texts.items()})
    assert chosen["x"] == (None, "missing")
    got = R.rescue(order, chosen, texts, {0: h})
    assert got["x"]["by_position"] and not got["x"]["complete"]
    assert len(A.split()) <= got["x"]["a"] and got["x"]["b"] < len(h) - len(B.split())
    # nothing was said between the neighbours: the line stays missing
    h2 = heard(A, 0.9, B)
    chosen2 = R.assign({k: [t | {"file": 0} for t in R.find_takes(v, h2)] for k, v in texts.items()})
    assert R.rescue(order, chosen2, texts, {0: h2}) == {}
    # and so does a line when what was said between them is something else entirely
    h3 = heard(A, 0.9, "sorry one second let me drink some water", 0.9, B)
    chosen3 = R.assign({k: [t | {"file": 0} for t in R.find_takes(v, h3)] for k, v in texts.items()})
    assert R.rescue(order, chosen3, texts, {0: h3}) == {}


def test_a_reading_in_order_is_aligned_as_a_whole_so_a_word_between_lines_goes_to_its_own_line():
    one = "The quote is above the owner's target, so it counters."
    two = "Eight rounds later there's a deal at 1.23 lakh rupees."
    # as a recogniser heard an accented reading: a lead-in, and "Eight rounds later" misheard
    h = heard("Now the quote is above the owner's target. So it counters.", 0.3, "A translator, there's a deal at 1 .23 lakh rupees.")
    texts = {"one": one, "two": two}
    # line by line, the second line takes "counters." for its misheard first word, and the first line loses its take
    alone = R.assign({k: [t | {"file": 0} for t in R.find_takes(v, h)] for k, v in texts.items()})
    assert h[alone["two"][0]["a"]]["w"] == "counters." and alone["one"][0] is None
    got = R.follow(["one", "two"], texts, h)
    assert (h[got["one"]["a"]]["w"], h[got["one"]["b"]]["w"]) == ("the", "counters.")   # the lead-in "Now" belongs to no line
    assert (h[got["two"]["a"]]["w"], h[got["two"]["b"]]["w"]) == ("A", "rupees.")
    assert got["one"]["exact"] and not got["two"]["exact"] and got["two"]["share"] >= R.PARTIAL  # flagged, and in its place
    # an earlier take that was said again is left out of the alignment
    h2 = heard(one, 0.8, one, 0.8, two)
    first = frozenset(range(len(one.split())))
    again = R.follow(["one", "two"], texts, h2, skip=first)
    assert again["one"]["a"] == len(one.split()) and again["two"]["a"] == 2 * len(one.split())


def test_a_later_file_replaces_an_earlier_take():
    first, redo = heard(A, 1.0, B), heard("um", 0.5, B)
    takes = [t | {"file": 0} for t in R.find_takes(B, first)] + [t | {"file": 1} for t in R.find_takes(B, redo)]
    take, verdict = R.choose(takes)
    assert verdict == "ok" and take["file"] == 1 and take["a"] == 1


def test_long_pauses_are_shortened_and_times_after_them_move():
    pauses = [[1.0, 1.3], [2.0, 3.6], [5.0, 5.95], [7.0, 7.9]]
    cuts = R.pause_cuts(pauses)
    assert cuts == [[2.3, 3.3], [5.3, 5.65]]                  # 0.6 s is left of each pause longer than 0.9 s
    assert R.retime(1.5, cuts) == 1.5                         # before any cut: unchanged
    assert R.retime(3.0, cuts) == 2.3                         # inside a cut: its start
    assert R.retime(4.0, cuts) == 3.0                         # after the first cut: 1 s earlier
    assert R.retime(6.0, cuts) == pytest.approx(6.0 - 1.0 - 0.35)


def _loud(total_s: float, *sounds: tuple[float, float]):
    import numpy as np

    out = np.zeros(round(total_s * 100), dtype=bool)
    for a, b in sounds:
        out[round(a * 100):round(b * 100)] = True
    return out


def test_a_take_is_cut_at_the_silences_around_it_not_at_the_recognisers_word_times():
    # sound: the previous line until 1.10 s, then silence; our line from 2.00 to 5.50; silence; the next line from 6.30.
    # The recogniser gave the silence before our first word to that word, ended the previous word and our last word
    # early, and started the next word inside our last word's tail.
    loud = _loud(8.0, (0.5, 1.10), (2.00, 5.50), (6.30, 7.5))
    h = [{"w": "guessing.", "s": 0.50, "e": 1.00}, {"w": "One", "s": 1.02, "e": 2.40}, {"w": "more", "s": 2.45, "e": 4.9},
         {"w": "out.", "s": 5.00, "e": 5.30}, {"w": "Case", "s": 5.32, "e": 6.60}, {"w": "one.", "s": 6.65, "e": 7.5}]
    assert R.edges(loud, h, 1, 3) == (1.94, 5.64)             # 60 ms before the sound starts, 140 ms after it ends
    assert R.edges(loud, h, 0, 0) == (0.44, 1.24)             # the previous line keeps its own tail
    assert R.edges(loud, h, 4, 5) == (6.24, 7.64)


def test_where_the_speech_runs_on_the_cut_is_between_the_two_words():
    loud = _loud(6.0, (0.5, 5.5))                             # no silence anywhere between the words
    h = [{"w": "before", "s": 0.5, "e": 1.9}, {"w": "Our", "s": 2.0, "e": 2.4}, {"w": "line.", "s": 2.5, "e": 3.0},
         {"w": "after", "s": 3.04, "e": 5.5}]
    t0, t1 = R.edges(loud, h, 1, 2)
    assert t0 == 1.95 and t1 == 3.02                          # halfway between the neighbouring words
    # a short silence inside a word (a stop consonant) is not taken for the gap between lines
    loud2 = _loud(6.0, (0.5, 2.1), (2.2, 5.5))
    assert R.edges(loud2, h, 1, 2) == (t0, t1)


def test_clips_are_levelled_towards_the_middle_one_within_a_limit():
    g = R.level_gains({"a": 0.10, "b": 0.08, "c": 0.125, "far": 0.01, "silent": 0.0})
    assert g["a"] == 1.0 and g["b"] == pytest.approx(1.25) and g["c"] == pytest.approx(0.8)
    assert g["far"] == pytest.approx(10 ** (4 / 20)) and g["silent"] == 1.0  # never more than 4 dB either way


# ---- what a recogniser heard in the synthetic recording

@pytest.fixture(scope="module")
def fixture():
    return (json.loads((FIX / "heard.json").read_text())["words"], json.loads((FIX / "lines.json").read_text()))


def _chosen(fixture):
    words, meta = fixture
    soft = frozenset(u for name in meta["asr_names"] for u in asr.units(name))
    return words, meta["lines"], R.assign({x["id"]: [t | {"file": 0} for t in R.find_takes(x["say"], words, soft)] for x in meta["lines"]})


def test_fixture_every_line_that_was_said_is_found_complete_and_in_order(fixture):
    _words, lines, got = _chosen(fixture)
    said = [x for x in lines if x["what"] != "never said"]
    assert len(said) >= 12
    assert all(got[x["id"]][0]["complete"] for x in said)
    # one line is flagged for a look and kept: the recogniser wrote "GSD" where "GST" was said
    assert [x["id"] for x in said if got[x["id"]][1] != "ok"] == ["intro-03"] and got["intro-03"][1] == "check"
    starts = [got[x["id"]][0]["a"] for x in said]
    assert starts == sorted(starts)
    for x in said:
        t = got[x["id"]][0]  # the recogniser's word times are loose around a silence (intro-04 starts half a second early) ...
        assert abs(t["s"] - x["kept_take"][0]) < 1.0 and abs(t["e"] - x["kept_take"][1]) < 1.0, x["id"]
        # ... so the engine cut at the silences in the audio: where the line was really put
        assert abs(x["cut"][0] - x["kept_take"][0]) < 0.15 and abs(x["cut"][1] - x["kept_take"][1]) < 0.2, x["id"]


def test_fixture_the_unsaid_line_is_missing(fixture):
    _, lines, got = _chosen(fixture)
    (gone,) = [x for x in lines if x["what"] == "never said"]
    assert got[gone["id"]] == (None, "missing")


def test_fixture_the_retake_is_kept_not_the_fumble_or_the_first_take(fixture):
    words, lines, got = _chosen(fixture)
    fumbled = next(x for x in lines if x["what"].startswith("fumbled"))
    twice = next(x for x in lines if x["what"] == "said twice")
    assert got[fumbled["id"]][0]["s"] > fumbled["first_try"][1]
    assert got[twice["id"]][0]["s"] > twice["first_take"][1]
    soft = frozenset(u for name in json.loads((FIX / "lines.json").read_text())["asr_names"] for u in asr.units(name))
    assert len(R.find_takes(twice["say"], words, soft)) == 2


def test_fixture_the_long_pause_was_shortened_in_the_cut_clip(fixture):
    _, lines, _ = _chosen(fixture)
    paused = next(x for x in lines if x["what"].startswith("a pause"))
    assert paused["pauses_shortened"] >= 1
    raw = paused["kept_take"][1] - paused["kept_take"][0]
    assert paused["clip_s"] < raw - 0.9  # 1.6 s of nothing became 0.6 s
    for x in lines:  # every other clip is as long as what was said, give or take the handles
        if "clip_s" in x and x is not paused and not x["pauses_shortened"]:
            assert abs(x["clip_s"] - (x["kept_take"][1] - x["kept_take"][0])) < 0.45, x["id"]


# ---------------------------------------------------------------- the caption check on a person's reading

def test_a_word_the_reader_added_belongs_to_the_sentence_it_was_spoken_with():
    import verify as V

    # "... goes out." <1.1 s> "Now case one ..." : "Now" is in no caption; it is spoken with the sentence after it
    h = heard("goes out.", 1.1, "Now case one.", 0.2, "The owner needs")
    owner = {0: 10, 1: 11, 3: 20, 4: 21, 5: 22, 6: 23, 7: 24}  # heard word -> caption word, as the alignment paired them
    got = V._spoken_with(h, owner)
    assert got[2] == 20 and {k: got[k] for k in owner} == owner
    # an afterthought hangs on to the sentence before it
    h = heard("came out the same", 0.1, "roughly.", 1.0, "And the judge")
    got = V._spoken_with(h, {0: 1, 1: 2, 2: 3, 3: 4, 5: 9, 6: 10, 7: 11})
    assert got[4] == 4
    # words before the first caption word or after the last go to that one
    h = heard("So, every week", 0.5, "that is all")
    assert V._spoken_with(h, {1: 5, 2: 6}) == {0: 5, 1: 5, 2: 6, 3: 6, 4: 6, 5: 6}
