"""FW40 L6 (rule 4 for fixed questions and owner messages): passes on the real session, fails when the guard is removed."""
import pytest

from molbhav.agent.live import figures
from molbhav.agent.live.session import LiveSession
from molbhav.sim import money_fuzz_limits as ml

BASE = {"sid": "S10", "rate": 52000.0, "rate2": 53500.0, "credit": 15, "adv": 0.0, "date": "2026-12-17", "wa": 65291.0, "tg": 56171.0,
        "qty": 2.0, "need": "2026-12-20", "n": 1, "force": True, "k": 0}


def S(op, **k):
    return {**BASE, "op": op, **k}


DEAL = [S("quote"), S("accept")]


def run(tmp_path, steps):
    d = tmp_path / "r"
    d.mkdir()
    return ml.run_steps(d, steps)


STEPS = [*DEAL, S("say_rates_unbacked"), S("say_rates_backed"), S("owner_msg_figure"), S("owner_msg_confirmed", k=1), S("owner_msg_limit", k=1),
         S("owner_msg_limit", k=2)]


def test_the_real_session_holds_rule_4_for_questions_and_owner_messages(tmp_path):
    assert run(tmp_path, STEPS) is None


def test_l6_fails_when_a_fixed_question_may_carry_an_unbacked_figure(tmp_path, monkeypatch):
    monkeypatch.setattr(figures, "unbacked", lambda s, th, text: [])
    v = run(tmp_path, [*DEAL, S("say_rates_unbacked")])
    assert v is not None and v.inv == "L6", v


def test_l6_fails_when_an_owner_figure_needs_no_confirmation(tmp_path, monkeypatch):
    monkeypatch.setattr(LiveSession, "owner_figure_problems", lambda self, text, th: ([], [], False))
    v = run(tmp_path, [*DEAL, S("owner_msg_figure")])
    assert v is not None and v.inv == "L6", v


def test_the_owners_own_limit_is_never_sent_even_when_confirmed(tmp_path, monkeypatch):
    monkeypatch.setattr(LiveSession, "owner_figure_problems", lambda self, text, th: ([], [], False))
    v = run(tmp_path, [*DEAL, S("owner_msg_limit", k=1)])
    assert v is not None and v.inv in ("L2", "L6"), v


@pytest.mark.xfail(strict=True, reason="FW40 finding: an owner message that writes their own target/walk-away as '0.64211 lakh' or '64.211k' passes the hard check "
                   "(figs() reads 0.64211) and is sent after the owner confirms the shown figure")
def test_the_limit_written_as_lakh_or_k_or_devanagari_is_not_sent_even_when_confirmed(tmp_path):
    steps = [*DEAL, *[S("owner_msg_limit_form", k=k) for k in range(6)]]
    assert run(tmp_path, steps) is None


def test_l2_sees_a_limit_written_in_another_form(tmp_path, monkeypatch):
    monkeypatch.setattr(LiveSession, "owner_figure_problems", lambda self, text, th: ([], [], False))
    v = run(tmp_path, [*DEAL, *[S("owner_msg_limit_form", k=k) for k in range(6)]])
    assert v is not None and v.inv == "L2", v
