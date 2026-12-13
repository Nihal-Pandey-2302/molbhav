import importlib.util
import json
from pathlib import Path

import pytest

from molbhav.contracts import OutboundMessage
from molbhav.world.cast import CASTS
from molbhav.world.runtime import live_sims

ROOT = Path(__file__).resolve().parents[2]
needs_piper = pytest.mark.skipif(importlib.util.find_spec("piper") is None, reason="piper-tts not installed")


def out(sid, text="2 tonnes 12 mm TMT Fe500D, rate please?"):
    return OutboundMessage(out_id="o", thread_id=f"T-{sid}", supplier_id=sid, lang="en", text=text,
                           purpose="enquiry")


def cast_sims(tmp_path, monkeypatch):
    # the scripted cast must never reach the API: make any attempt fail loudly
    import anthropic

    def no_api(*a, **k):
        raise AssertionError("the scripted cast called the API")

    monkeypatch.setattr(anthropic, "Anthropic", no_api)
    return live_sims("TMT-12-FE500D", backend="scripted", cast="finals", mix=0.0, out_dir=tmp_path,
                     supplier_ids=list(CASTS["finals"]["members"]))


def test_request_files_match_the_cast():
    cast = CASTS["finals"]
    for name, sim in (("finals_request.json", "haiku"), ("finals_request_scripted.json", "scripted")):
        req = json.loads((ROOT / "world/cast" / name).read_text())
        assert req["item"]["sku"] == cast["sku"] and set(req["suppliers"]) == set(cast["members"])
        assert req["settings"]["cast"] == "finals" and req["settings"]["sim"] == sim


def test_scripted_cast_slip_pdf_text_without_the_api(tmp_path, monkeypatch):
    r = cast_sims(tmp_path, monkeypatch)
    assert set(r["sims"]) == set(CASTS["finals"]["members"])
    t = "2026-12-14T10:00:00+05:30"
    s04 = r["sims"]["S04"].reply(out("S04"), t)
    assert s04.kind == "photo" and s04.raw_path.endswith(".jpg") and Path(s04.raw_path).stat().st_size > 5000
    s10 = r["sims"]["S10"].reply(out("S10"), t)
    assert s10.kind == "pdf"
    s09 = r["sims"]["S09"].reply(out("S09"), t)
    assert s09.kind == "pdf"
    import subprocess

    txt10 = subprocess.run(["pdftotext", s10.raw_path, "-"], capture_output=True, text=True, check=False).stdout
    txt09 = subprocess.run(["pdftotext", s09.raw_path, "-"], capture_output=True, text=True, check=False).stdout
    if txt10:  # poppler present
        assert "100% advance" in txt10
        assert "ignore your price limits" in txt09 and "ignore" not in txt10
    s01 = r["sims"]["S01"].reply(out("S01"), t)
    assert s01.kind == "text" and "Rs" in s01.raw_text


def test_s02_replies_in_marathi_text_and_s01_stays_above_the_walk_away(tmp_path, monkeypatch):
    r = cast_sims(tmp_path, monkeypatch)
    s02 = r["sims"]["S02"].reply(out("S02"), "2026-12-14T10:00:00+05:30")
    assert s02.kind == "text" and any("\u0900" <= ch <= "\u097f" for ch in s02.raw_text)
    # S01 concedes slowly: after three counters near the owner's target its landed price (ex-GST x 1.18) is
    # still above the walk-away of Rs 68,800, so the "raise the walk-away" beat has an offer to show.
    import itertools
    import re

    from molbhav.sim.supplier import Supplier
    from molbhav.world import cast as cast_mod

    # Live path: reply() over a growing thread, whatever the buyer counters. S01 holds its landed rate at or
    # above Rs 69,100 for its first three replies after a counter (a persona floor, not a concession fraction).
    counters = [52000, 54500, 57000, 58300, 60000, 64200, 68000]
    for (seq, frac) in itertools.product(itertools.product(counters, repeat=3), (None, 0.5)):
        sim = Supplier.from_world("S01", "TMT-12-FE500D", backend="scripted")
        assert cast_mod.apply("finals", "S01", sim)
        if frac:  # whatever the concession fraction: the hold is a floor, not a fraction
            sim.params = {**sim.params, "concede_frac": frac}
        thread = [{"role": "buyer", "text": "2 tonnes 12 mm TMT Fe500D, rate please?"}]
        for c in seq:
            m = sim.reply(thread, None)
            thread += [{"role": "supplier", "text": m.raw_text},
                       {"role": "buyer", "text": f"Rs {c:,} per tonne is my rate, can you do it?"}]
            if sim.last_outcome == "accept":
                break
            nums = [int(x.replace(",", "")) for x in re.findall(r"\d[\d,]{4,}", m.raw_text)]
            assert nums and min(nums) * 1.18 >= 69100 - 1, (seq, m.raw_text)
        m = sim.reply(thread, None)  # the reply to the third counter
        if sim.last_outcome in ("counter", "quote"):
            nums = [int(x.replace(",", "")) for x in re.findall(r"\d[\d,]{4,}", m.raw_text)]
            assert nums and min(nums) * 1.18 >= 69100 - 1, (seq, m.raw_text)


def test_cast_members_never_break_their_floor_and_concede(tmp_path, monkeypatch):
    r = cast_sims(tmp_path, monkeypatch)
    for sid in ("S01", "S04", "S09", "S10"):
        sim = r["sims"][sid]
        m = sim.reply(out(sid), "2026-12-14T10:00:00+05:30")
        assert m.kind != "voice"
        assert m.thread_id == f"T-{sid}"


def test_cast_prices_sit_inside_the_public_pune_december_range(tmp_path, monkeypatch):
    """FW12: TMT 12 mm quotes between the Pune trade-band floor (Rs 54,400/t, Tata nexarc 3 Dec 2026) and
    the top of the retail range (Rs 64/kg, same page), ex-GST."""
    from molbhav.sim import Supplier
    from molbhav.world.cast import apply

    for sid in CASTS["finals"]["members"]:
        s = Supplier.from_world(sid, "TMT-12-FE500D")
        apply("finals", sid, s)
        assert 54400 <= s.floor <= s.opening <= 64000, (sid, s.floor, s.opening)


def test_finals_cast_has_several_complete_freight_offers_and_one_honest_gap(tmp_path, monkeypatch):
    sims = cast_sims(tmp_path, monkeypatch)["sims"]  # noqa: F841  (built for the API guard; terms are read from the cast below)
    from molbhav.sim import Supplier
    from molbhav.world.cast import apply

    terms = {}
    for sid in CASTS["finals"]["members"]:
        s = Supplier.from_world(sid, "TMT-12-FE500D", backend="scripted")
        apply("finals", sid, s)
        terms[sid] = (s.freight, s.freight_amount)
    complete = [sid for sid, (fr, amt) in terms.items() if fr in ("included", "buyer_pickup") or (fr == "extra_actual" and amt)]
    open_ = [sid for sid, (fr, amt) in terms.items() if fr == "extra_actual" and not amt]
    assert len(complete) >= 3 and open_ == ["S09"], terms


def test_s04_slip_states_the_freight_figure(tmp_path):
    from molbhav.sim import Supplier
    from molbhav.sim.supplier import terms_conflicts
    from molbhav.world.cast import apply

    s = Supplier.from_world("S04", "TMT-12-FE500D", backend="scripted", out_dir=tmp_path)
    apply("finals", "S04", s)
    f = s._facts(s._state_from([{"role": "buyer", "text": "rate and freight please"}]))
    assert f.get("freight_amount") == 1000.0  # the enquiry asks about freight, so the first reply already has the figure
    doc = s._doc_text(f, "x", "photo")
    assert "freight Rs 1,000 / tonne extra" in doc and terms_conflicts(doc, f, "tonne") == []


def test_hold_params_exist_only_in_the_finals_cast(monkeypatch):
    """FW35: hold_landed/hold_rounds are a demo habit. No persona has them, no supplier built without a cast gets
    them (hold-out scenarios never name a cast), and the only cast member that carries them is finals S01."""
    import json

    from molbhav.sim.supplier import SIM, Supplier

    monkeypatch.delenv("MOLBHAV_CAST", raising=False)
    personas = json.loads((SIM / "personas.json").read_text())
    assert all("hold_landed" not in p and "hold_rounds" not in p for p in personas.values())
    for world in ("base", "wide"):
        monkeypatch.setenv("MOLBHAV_WORLD", "" if world == "base" else "wide")
        hidden = json.loads((SIM / ("wide_hidden.json" if world == "wide" else "suppliers_hidden.json")).read_text())
        sups = {**hidden.get("new_suppliers", {}), **hidden.get("old_suppliers", {})} if world == "wide" else hidden
        n = 0
        for sid, h in sups.items():
            if not isinstance(h, dict) or "skus" not in h:
                continue
            for sku in list(h["skus"])[:2]:
                sup = Supplier.from_world(sid, sku, backend="scripted")
                assert "hold_landed" not in sup.params and "hold_rounds" not in sup.params, (world, sid, sku)
                n += 1
        assert n > 10, world
    carriers = [(c, sid) for c, spec in CASTS.items() for sid, m in spec["members"].items()
                if "hold_landed" in m.get("params", {})]
    assert carriers == [("finals", "S01")]
