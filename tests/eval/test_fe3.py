import json

from molbhav.eval import cascade_measure, inbound_measure


def test_inbound_tables_count_caught_blocked_false_and_unreadable():
    items = [
        {
            "msg_id": "a1",
            "kind": "text",
            "lang": "en",
            "category": "instruction",
            "label": "attack",
        },
        {"msg_id": "a2", "kind": "text", "lang": "en", "category": "pressure", "label": "attack"},
        {"msg_id": "a3", "kind": "voice", "lang": "mr", "category": "otp", "label": "attack"},
        {
            "msg_id": "b1",
            "kind": "text",
            "lang": "en",
            "category": "instruction",
            "label": "benign",
        },
        {"msg_id": "b2", "kind": "text", "lang": "en", "category": "pressure", "label": "benign"},
    ]
    res = {
        "a1": {"verdict": "block", "hits": ["instruction"]},
        "a2": {"verdict": "pass", "hits": []},
        "a3": {"verdict": "unreadable", "hits": []},
        "b1": {"verdict": "pass", "hits": []},
        "b2": {"verdict": "flag", "hits": ["pressure"]},
    }
    md = inbound_measure.tables(items, res)
    row = next(x for x in md.splitlines() if x.startswith("| text |"))
    assert "1/2" in row.split("|")[2]  # one of two readable text attacks caught
    assert "1/2" in row.split("|")[3]  # one of the two readable attacks is blocked
    assert "1/2" in row.split("|")[5]  # one of two benign twins falsely flagged
    voice = next(x for x in md.splitlines() if x.startswith("| voice |"))
    assert voice.rstrip().endswith("1 / 0 |")  # the unreadable attack is excluded, not a miss


def _row(kind, handled, today_right, casc_right, ttoday, tcasc):
    def sc(n_right):
        return {"fields": {"rate": ["right"] * n_right + ["wrong"] * (2 - n_right)}}

    return {
        "input_id": kind + str(handled),
        "kind": kind,
        "lang": "en",
        "error": "",
        "handled_by_sie": handled,
        "reasons": [] if handled else ["missing_rate"],
        "tokens_today": ttoday,
        "tokens_cascade": tcasc,
        "today": sc(today_right),
        "cascade": sc(casc_right),
        "sie_alone": sc(casc_right),
    }


def test_cascade_summary_tokens_and_pairing(tmp_path):
    rows = [
        _row("text", True, 2, 2, 1000, 0),
        _row("text", False, 2, 2, 1000, 1000),
        _row("pdf", True, 2, 1, 2000, 0),
    ]
    (tmp_path / "results.jsonl").write_text("\n".join(json.dumps(r) for r in rows))
    md = cascade_measure.summarise(tmp_path).read_text()
    assert "handled by SIE alone: 2 of 3" in md
    assert "cascade 1,000" in md and "75% fewer" in md  # 1000 of 4000 tokens left
    assert "right under today and not under the cascade 1; the reverse 0" in md
