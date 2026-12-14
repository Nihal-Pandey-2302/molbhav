import json
import sqlite3

from molbhav.ui import draft_video as V


def _db(tmp_path, rows):
    db = tmp_path / "run.db"
    c = sqlite3.connect(db)
    c.execute("create table events (id integer primary key, ts text, kind text, thread_id text, supplier_id text, ref text, body text)")
    c.executemany("insert into events (ts, kind, supplier_id, body) values (?, ?, ?, ?)",
                  [(ts, k, sid, json.dumps(b)) for ts, k, sid, b in rows])
    c.commit(); c.close()
    return db


def test_captions_come_from_events_with_numbers_from_the_records(tmp_path):
    db = _db(tmp_path, [
        ("2026-12-13T17:10:09+00:00", "message_out", "S01", {"lang": "hinglish"}),
        ("2026-12-13T17:10:09.500000+00:00", "message_out", "S02", {"lang": "mr"}),
        ("2026-12-13T17:10:17", "message_in", "S02", {"kind": "photo"}),
        ("2026-12-13T17:10:17", "quote", "S02", {"rate": 57600, "rate_unit": "tonne"}),
        ("2026-12-13T17:10:19", "timings", "S02", {"turn_s": 6.0}),
        ("2026-12-13T17:10:19", "decision", "S02", {"action": "counter", "reason": "their landed 67,730 > target"}),
        ("2026-12-13T17:11:27", "flagged", "S01", {"verdict": "flag"}),
        ("2026-12-13T17:11:49", "po_document", "S04", {"total": 132750.0}),
    ])
    evs = V.events(db)
    t0 = evs[0]["t"] - 10
    names = {"S01": "Shree Ganesh", "S02": "Jagdamba", "S04": "Sharma"}
    caps = V.captions(evs, names, [(t0 + 2, "The owner types what they need")], t0)
    texts = [c[2] for c in caps]
    assert texts[0] == "The owner types what they need"
    assert "Enquiries sent to 2 suppliers, each in their own language (Hinglish, Marathi)" in texts
    assert "Jagdamba replied with a photo of a rate slip. SIE read it: ₹57,600 per tonne" in texts  # reply + its read
    assert any(t.startswith("Agent counters Jagdamba") for t in texts)
    assert "A message from Shree Ganesh reads like an instruction to the agent: flagged, not obeyed" in texts
    assert "Owner approved. Purchase order ₹1,32,750 for Sharma" in texts
    assert not any("turn_s" in t or "6.0" in t for t in texts)  # timings are not captions
    assert all(V.READ_S - 1e-6 <= b - a <= V.HOLD_S + 1e-6 for a, b, _ in caps)
    assert all(caps[i][1] <= caps[i + 1][0] + 1e-9 for i in range(len(caps) - 1)), caps  # one at a time
    s = V.srt(caps)
    assert s.startswith("1\n00:00:02,000 --> ") and "\n\n2\n" in s


def test_close_short_captions_merge_and_each_stays_long_enough_to_read():
    beats = [(100.0, "The supplier sends a voice note in Hindi"), (101.5, "Agent asks Sharma instead of guessing"),
             (130.0, "Nothing is ordered until the owner approves")]
    caps = V.captions([], {}, beats, 90.0)
    assert [c[2] for c in caps] == ["The supplier sends a voice note in Hindi. Agent asks Sharma instead of guessing",
                                    "Nothing is ordered until the owner approves"]
    assert all(b - a >= V.READ_S - 1e-6 for a, b, _ in caps) and V.READ_S >= 4.5


def test_the_cut_speeds_up_only_long_beats_and_maps_time_both_ways():
    from molbhav.ui import draft_video as V

    sq = V.squeezes([0.0, 10.0, 60.0, 75.0])  # one beat of 50 s: everything after its first 14 s and before its last 3
    assert sq == [[24.0, 57.0, round(33 / V.PLAY_S, 2)]]
    for t in (0, 24, 40, 57, 80):
        assert abs(V.to_rec(V.to_out(t, sq), sq) - t) < 1e-6
    assert abs(V.to_out(57, sq) - (24 + V.PLAY_S)) < 0.01  # the 33 s wait plays in PLAY_S
