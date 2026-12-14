"""FA58 / rule 4 for the messages that bypass the claim checker: a fixed question's figures must be on record (else the figure-free wording
goes), and an owner-typed figure on no record needs the owner's yes. claim_check_ok is stamped honestly on every path."""
from test_po_equals_accept_fa51 import _events, _feed, _line, _session

from molbhav.agent.live import figures


def _outs(s):
    return _events(s, "message_out")


def _th(s):
    return next(iter(s.state.threads.values()))


class M:
    msg_id = "mx"

    def __init__(self, tid):
        self.thread_id, self.supplier_id, self.lang = tid, "S10", "hinglish"


def test_figures_read_devanagari_and_commas():
    assert figures.figs("दर ६४,१९२ प्रति टन, 2 tonne") == [64192.0, 2.0]


def test_a_fixed_question_with_an_unbacked_figure_sends_the_figure_free_wording(tmp_path):
    s = _session(tmp_path)
    tid = _feed(s, "m1", "52000 per tonne", [_line("m1", 52000.0)])
    ok = s._say(M(tid), "q1", "Kya Rs 66,439 doosra quote hai? Maine Rs 64,192 padha.", plain=s.PLAIN_RATES)
    assert ok
    out = _outs(s)[-1]
    assert out["text"] == s.PLAIN_RATES[_th(s).lang] and "66" not in out["text"] and out["claim_check_ok"] is True
    assert s.store.db.execute("select count(*) from audit where tool='say_figure_blocked'").fetchone()[0] == 1


def test_a_fixed_question_with_unbacked_figure_and_no_plain_wording_is_dropped(tmp_path):
    s = _session(tmp_path)
    tid = _feed(s, "m1", "52000 per tonne", [_line("m1", 52000.0)])
    n = len(_outs(s))
    assert s._say(M(tid), "q2", "Rate Rs 71,234 hai kya?") is False
    assert len(_outs(s)) == n


def test_a_fixed_question_naming_a_figure_from_their_own_message_or_quote_line_is_sent_as_written(tmp_path):
    s = _session(tmp_path)
    tid = _feed(s, "m1", "52000 per tonne aur 53500 bhi", [_line("m1", 52000.0)])
    n = len(_outs(s))
    assert s._say(M(tid), "q3", "Aapne Rs 53,500 aur Rs 52,000 bataya. Kaun sa?", plain=s.PLAIN_RATES)  # 53,500 in their text, 52,000 a quote line
    assert _outs(s)[n]["text"].startswith("Aapne Rs 53,500") and _outs(s)[n]["claim_check_ok"] is True


def test_a_per_kg_figure_of_a_per_tonne_quote_is_on_record(tmp_path):
    s = _session(tmp_path)
    tid = _feed(s, "m1", "52000 per tonne", [_line("m1", 52000.0)])
    assert figures.unbacked(s, _th(s), "Rs 52 per kg?") == []
    assert figures.unbacked(s, _th(s), "Rs 53 per kg?") == [53.0]
    del tid


def _owner(s, text, **body):
    th = _th(s)
    r = {"id": 900 + len(_outs(s)), "kind": "message", "supplier_id": th.supplier_id, "body": {"text": text, **body}}
    s.store.db.execute("insert or ignore into owner_actions(id, ts, kind, supplier_id, body) values(?,?,?,?,?)", (r["id"], "t", "message", th.supplier_id, "{}"))
    s._owner_message(r, th, text)
    return r


def test_an_owner_figure_on_no_record_asks_to_confirm_and_sends_nothing(tmp_path):
    s = _session(tmp_path)
    _feed(s, "m1", "52000 per tonne", [_line("m1", 52000.0)])
    n = len(_outs(s))
    _owner(s, "Bhai 99999 bhejo")
    assert len(_outs(s)) == n
    q = _events(s, "owner_confirm_needed")
    assert len(q) == 1 and q[0]["figures"] == [99999.0] and "isn't in any quote we have" in q[0]["question"] and not _events(s, "owner_action_rejected")


def test_the_owners_yes_sends_it_stamped_claim_check_false_and_recorded(tmp_path):
    s = _session(tmp_path)
    _feed(s, "m1", "52000 per tonne", [_line("m1", 52000.0)])
    _owner(s, "Bhai 99999 bhejo", confirm_figures=[99999.0])
    out = _outs(s)[-1]
    assert out["text"] == "Bhai 99999 bhejo" and out["claim_check_ok"] is False and out["approved_by"] == "human"
    ev = _events(s, "owner_confirmed_figure")
    assert len(ev) == 1 and ev[0]["figures"] == [99999.0]


def test_a_yes_for_another_figure_does_not_cover_this_one(tmp_path):
    s = _session(tmp_path)
    _feed(s, "m1", "52000 per tonne", [_line("m1", 52000.0)])
    n = len(_outs(s))
    _owner(s, "Bhai 99999 bhejo", confirm_figures=[88888.0])
    assert len(_outs(s)) == n and _events(s, "owner_confirm_needed")


def test_owner_text_with_only_record_figures_is_claim_checked_true_and_limits_are_never_confirmable(tmp_path):
    s = _session(tmp_path)
    _feed(s, "m1", "52000 per tonne", [_line("m1", 52000.0)])
    _owner(s, "Aapka 52000 ka rate theek hai")
    assert _outs(s)[-1]["claim_check_ok"] is True
    n = len(_outs(s))
    _owner(s, "Mera budget 64200 hai", confirm_figures=[64200.0])  # the target: no yes can send it
    assert len(_outs(s)) == n and _events(s, "owner_action_rejected")


def test_the_owners_own_price_below_the_walk_away_is_allowed_and_stamped_unchecked(tmp_path):
    s = _session(tmp_path)
    _feed(s, "m1", "52000 per tonne", [_line("m1", 52000.0)])
    _owner(s, "Rate 58000 bol raha hoon")
    assert _outs(s)[-1]["claim_check_ok"] is None and not _events(s, "owner_confirm_needed")


def test_lakh_and_k_forms_read_as_the_full_value():
    assert figures.figs("0.64211 lakh mein de do") == [64211.0]
    assert figures.figs("64.211k, 64 hazaar, 2 lac, 5 kg, ६४.२११k") == [64211.0, 64000.0, 200000.0, 5.0, 64.211 * 1000]
    assert figures.figs("१.५ लाख") == [150000.0]


def test_the_owners_target_in_lakh_or_k_form_is_never_sent_even_with_a_yes(tmp_path):
    s = _session(tmp_path)
    _feed(s, "m1", "52000 per tonne", [_line("m1", 52000.0)])
    n = len(_outs(s))
    for t in ("Bhai 0.642 lakh mein de do", "Bhai 64.2k mein de do", "Bhai 64.2 hazaar mein de do"):
        _owner(s, t, confirm_figures=[0.642, 64.2])
    assert len(_outs(s)) == n and len(_events(s, "owner_action_rejected")) == 3 and not _events(s, "owner_confirm_needed")
