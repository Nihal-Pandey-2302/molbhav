"""Coordinator-owned: the shared contracts round-trip through JSON and the CLI loads."""

from molbhav import contracts as c
from molbhav.cli import main


def test_quote_line_round_trip_ignores_unknown_keys():
    line = c.QuoteLine(
        quote_line_id="q1",
        supplier_id="s1",
        raw_item="12 sutta saria",
        rate=58.5,
        rate_unit="kg",
        gst_included=None,
        spans={"rate": {"msg_id": "m1", "start": 10, "end": 14, "text": "58.5"}},
    )
    text = c.to_json(line).replace('"quote_line_id"', '"added_later": 1, "quote_line_id"', 1)
    back = c.from_json(c.QuoteLine, text)
    assert back == line
    assert back.gst_included is None  # unknown GST must survive as "unknown", not False


def test_non_ascii_survives():
    msg = c.InboundMessage(
        msg_id="m1", thread_id="t1", supplier_id="s1", ts="2026-12-02T10:00:00+05:30",
        kind="text", raw_text="बारा एमएम सरिया 58 रुपये किलो",
    )
    assert "सरिया" in c.to_json(msg)
    assert c.from_json(c.InboundMessage, c.to_json(msg)) == msg


def test_enumerations_match_the_plan():
    assert c.CONFIGS == ("full", "baseline", "no_sie")
    assert c.INPUT_KINDS == ("text", "voice", "photo", "pdf")
    assert "accept_pending_approval" in c.ACTIONS and "hold" in c.ACTIONS


def test_cli_with_no_command_prints_help_and_returns_2(capsys):
    assert main([]) == 2
    assert "usage: molbhav" in capsys.readouterr().out
