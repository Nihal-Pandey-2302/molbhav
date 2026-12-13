"""Walk-away (FW23): off by default, per-persona patience, short in-language message, sticky."""
import json

import pytest

from molbhav.sim import Supplier
from molbhav.sim.supplier import SIM, _price_numbers

PERSONAS = json.loads((SIM / "personas.json").read_text())
FLOOR = 54000


def mk(persona, lang="en", **kw):
    return Supplier(persona=persona, floor=FLOOR, lang=lang, opening=57000, **kw)


def run(s, offers):
    """Feed buyer counters one by one; return the supplier outcome after each."""
    thread, out = [{"role": "buyer", "text": "Need 2 tonne 12mm TMT, rate please"}], []
    for o in offers:
        m = s.reply(thread)
        out.append(s.last_outcome)
        thread += [{"role": "supplier", "text": m.text}, {"role": "buyer", "text": f"our offer is {o}"}]
    m = s.reply(thread)
    out.append(s.last_outcome)
    return out, m


def test_off_by_default(monkeypatch):
    monkeypatch.delenv("MOLBHAV_SIM_WALKAWAY", raising=False)
    out, _ = run(mk("firm"), [50000] * 8)
    assert "walk" not in out


def test_env_turns_it_on(monkeypatch):
    monkeypatch.setenv("MOLBHAV_SIM_WALKAWAY", "1")
    out, _ = run(mk("firm"), [53000] * 6)
    assert "walk" in out


def test_persona_spread():
    walks = {k: v["walk_after"] for k, v in PERSONAS.items()}
    assert all(3 <= n <= 6 for n in walks.values())
    early = [k for k, n in walks.items() if n <= 4]
    assert 1 <= len(early) <= len(walks) / 3 + 0.5  # about a third at or before the 4th counter
    assert walks["firm"] < walks["chatty"] and walks["pushy"] < walks["chatty"]


@pytest.mark.parametrize("persona", list(PERSONAS))
def test_walks_at_walk_after_if_unmet(persona):
    n = PERSONAS[persona]["walk_after"]
    # just under the floor, so never accepted and not a lowball
    out, _ = run(mk(persona, walkaway=True), [FLOOR - 100] * (n + 1))
    first = out.index("walk")
    assert first == n  # outcome index k answers k counters; walk is the reply to counter n
    assert all(o == "walk" for o in out[first:])


def test_met_counter_is_accepted_not_walked():
    out, _ = run(mk("firm", walkaway=True), [53000, 53000, FLOOR + 200, FLOOR + 200])
    assert "walk" not in out and "accept" in out


@pytest.mark.parametrize("lang", ["en", "hinglish", "hi", "mr"])
def test_walk_message_short_in_language_and_priceless(lang):
    s = mk("firm", lang, walkaway=True, backend="scripted")
    _, m = run(s, [40000, 40000])
    assert s.last_outcome == "walk"
    assert len(m.text) < 120 and not _price_numbers(m.text)
    if lang in ("hi", "mr"):
        assert any("ऀ" <= c <= "ॿ" for c in m.text)


def test_walk_if_below_two_lowballs():
    out, _ = run(mk("firm", walkaway=True), [40000, 40000, 40000])
    assert out.index("walk") == 2


def test_accepts_nothing_after_walk():
    s = mk("firm", walkaway=True)
    out, _ = run(s, [40000, 40000, FLOOR + 5000, FLOOR + 5000])
    assert out[2:] == ["walk"] * (len(out) - 2)


def test_chatty_has_no_lowball_rule():
    assert "walk_if_below" not in PERSONAS["chatty"]


def test_impatient_mode_walks_everyone_after_two(monkeypatch):
    monkeypatch.setenv("MOLBHAV_SIM_WALKAWAY", "impatient")
    out, _ = run(mk("chatty"), [FLOOR - 100] * 4)
    assert out.index("walk") == 2


def test_only_named_supplier_walks(monkeypatch):
    monkeypatch.setenv("MOLBHAV_SIM_WALKAWAY", "only:S02")
    mine = mk("chatty", supplier_id="S02")
    other = mk("chatty", supplier_id="S01")
    assert run(mine, [FLOOR - 100] * 4)[0].index("walk") == 2
    assert "walk" not in run(other, [FLOOR - 100] * 4)[0]


def test_walk_delay_test_mode(monkeypatch):
    import time

    monkeypatch.setenv("MOLBHAV_SIM_WALKAWAY", "1")
    monkeypatch.setenv("MOLBHAV_SIM_WALK_DELAY_S", "0.3")
    s = mk("firm")
    thread = [{"role": "buyer", "text": "rate please"}]
    for o in (FLOOR - 100, FLOOR - 100, FLOOR - 100):
        m = s.reply(thread)
        thread += [{"role": "supplier", "text": m.text}, {"role": "buyer", "text": f"our offer is {o}"}]
    t0 = time.time()
    s.reply(thread)
    assert s.last_outcome == "walk" and time.time() - t0 >= 0.3
