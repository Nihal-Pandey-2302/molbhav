import json

from molbhav.ui import deck_finals as D


def test_every_number_is_a_slot_until_its_file_exists():
    page, open_slots = D.render({})
    assert page.count('<section class="slide') == 13  # the 7-minute talk (8 slides), then backups B1-B5
    assert "8 / 8" in page and ">B4<" in page and "What Molbhav checks before acting" in page and "One screen: who offered" not in page
    assert set(open_slots) <= set(D.SLOTS) and "holdout_deals" in open_slots
    assert 'class="ph"' in page


def test_slots_fill_from_the_numbers_file_and_evidence_is_quoted_verbatim():
    _page, open_slots = D.render({k: 7 for k in D.SLOTS})
    # the SIE table reads its usage file, slide 7 reads sie's research, and slide 5 needs eval's sie_depth object
    assert set(open_slots) <= {"sie_models", "competitors", "sie_depth"}
    assert all(q in D.EVIDENCE.read_text() for _h, q, _s in D._evidence())
    assert len(D._evidence()) == 3


def test_sie_slide_lists_only_models_in_the_recording(tmp_path, monkeypatch):
    import json
    recs = [{"model": "google/gemma-4-31B-it", "served_model": "google/gemma-4-31B-it", "call": "intent",
             "serverless": True, "latency_s": 1.2},
            {"model": "google/gemma-4-31B-it", "served_model": "knowledgator/gliclass-multilang-ultra", "call": "extract",
             "serverless": False, "latency_s": 2.0, "fallback": "google/gemma-4-31B-it"},
            {"model": "openai/whisper-large-v3-turbo", "call": "transcribe", "serverless": True, "latency_s": 3.0}]
    u = tmp_path / "sie_usage.jsonl"
    u.write_text("\n".join(json.dumps(r) for r in recs) + "\n")
    monkeypatch.setattr(D, "USAGE", u)
    page, open_slots = D.render({})
    assert "<h1>The SIE models in one negotiation" in page and "sie_models" not in open_slots  # slide 5 carries the count
    assert "gemma-4-31B-it" in page and "stood in for gemma-4-31B-it (1)" in page
    assert "PaddleOCR" not in page and "docling" not in page  # nothing hand-listed


def test_guard_numbers_come_from_evals_results_file():
    g = D._guard()
    if not D.GUARD.exists():
        assert g == {}
        return
    assert g["guard_bad_n"] > 0 and 0 <= g["guard_bad_blocked"] <= g["guard_bad_n"]
    page, _ = D.render({})
    assert f'{g["guard_bad_blocked"]} of\n  {g["guard_bad_n"]} bad messages blocked' in page
    assert "screened" not in page  # the inbound screen is off for the final: no claim about it


def test_draft_render_marks_every_slide_and_lists_sources():
    from molbhav.ui import deck_finals as D

    nums = {"ask_acc": "24 of 25", "judge_typed": "40 of 40"}
    src = {"ask_acc": "bench/results/ask/SUMMARY.md", "judge_typed": "bench/results/jt/SUMMARY.md"}
    notes = [{"say": f"slide {i}", "click": "x" if i == 3 else None} for i in range(1, 15)]
    page, open_slots = D.render(nums, draft="DRAFT · test", notes=notes, sources=src)
    assert page.count('data-draft="DRAFT · test"') == 14  # thirteen slides and the appendix
    assert page.count('<aside class="notes">') == 14 and "Click: x" in page
    assert "bench/results/ask/SUMMARY.md" in page and "24 of 25" in page
    assert "ask_acc" not in open_slots and "holdout_n" in open_slots
    plain, _ = D.render(nums)
    assert "data-draft" not in plain and '<aside class="notes">' not in plain


def test_sie_rows_skip_cascade_wrapper_and_label_untagged_gliclass(tmp_path):
    from molbhav.ui import deck_finals as D

    u = tmp_path / "sie_usage.jsonl"
    recs = [{"call": "extract-cascade", "model": "cascade", "latency_s": 4.0, "step": "extract", "cached": False},
            {"call": "extract", "model": "knowledgator/gliclass-multilang-ultra", "latency_s": 7.2, "serverless": False,
             "cached": False, "labels": ["quote", "counter"]},
            {"call": "embed", "model": "BAAI/bge-m3", "latency_s": 0.9, "serverless": True, "cached": False}]
    u.write_text("\n".join(json.dumps(r) for r in recs) + "\n")
    rows = D._sie_rows(u)
    assert [r["model"].split("/")[-1] for r in rows] and all("cascade" not in r["model"] for r in rows)
    gl = next(r for r in rows if "gliclass" in r["model"])
    assert gl["steps"] == ["fallback classifier"]
    assert len(rows) == 2 and "<h1>The SIE models in one negotiation" in D.render({}, usage=u)[0]


def test_slide2_market_facts_are_read_from_worlds_file(tmp_path):
    from molbhav.ui import deck_finals as D

    m = D.market()
    if m is None:  # world's file not in this checkout
        return
    page = D.render({})[0]
    assert f"differ by {m['spread']} in one fortnight" in page and "Example" in page
    assert f"{m['low_rate']} → {m['low_landed']}" in page and "Synthetic scenario" in page
    assert "approximately 36% of the total construction cost" in page and "Urban Science 2024" in page
    assert "Same steel, different prices" in page and "Prices move within weeks" not in page
    assert "sellers quote" not in page and "55" + "–65%" not in page
    f = tmp_path / "d.json"
    f.write_text("{}")
    assert D.market(f) is None  # a missing or partial file drops the cards back to the evidence quotes


def test_cascade_figures_come_from_the_newest_final_rerun(tmp_path):
    """The cascade row, slide 5 note, slide 6 KPI and narration read eval's newest cascade-eval-final-* SUMMARY."""
    import re
    from pathlib import Path

    from molbhav.ui import deck_draft
    p = deck_draft.cascade_file()
    assert p.parent.name.startswith("cascade-eval-final-")
    n, src = deck_draft.numbers(session=Path("no-session"))
    keys = ("cascade_sie_share", "cascade_token_cut", "cascade_acc_frontier", "cascade_acc", "cascade_cells",
            "cascade_inputs", "cascade_broken", "cascade_fixed", "cascade_p", "cascade_photo_frontier", "cascade_photo")
    assert all(n.get(k) for k in keys) and all(Path(src[k]).resolve() == p.resolve() for k in keys)
    text = p.read_text()
    assert f"({n['cascade_sie_share']})" in text and f"({n['cascade_token_cut']} fewer)" in text
    assert re.match(r"p (<|=) \d", n["cascade_p"])  # a sentence's full stop never becomes part of the number
    page, _open = D.render({k: n[k] for k in keys if k in D.SLOTS})
    assert n["cascade_acc_frontier"] in page and n["cascade_acc"] in page


def test_the_final_talk_runs_seven_slides_in_the_run_of_shows_order():
    import re

    page, _ = D.render({})
    kick = re.findall(r'<div class="kicker">([^<]*)</div>', page)
    assert kick[:7] == ["Problem", "Live", "The numbers", "Superlinked SIE, in depth", "Since mentoring", "Keeping pace",
                        "Try it"]  # slide 1 has none
    assert all(k.startswith("Backup") for k in kick[-5:])


def test_numbers_slide_is_all_slots_and_minutes_appear_only_when_measured():
    keys = ["holdout_deals", "holdout_n", "baseline_deals", "limit_breaches", "bluffs_sent", "bluffs_blocked",
            "headline_not_cheapest", "scale_order_inr", "scale_order_mean_inr", "scale_n", "saved_per_rupee",
            "scale_month_inr", "scale_orders_month", "scale_assumption",
            "saved_vs_baseline_inr", "owner_actions", "messages_handled", "cost_inr", "cost_usd", "cost_frontier_usd",
            "cost_sie_usd", "fx_note"]
    _, open_slots = D.render({})
    assert set(keys) <= set(open_slots) <= set(D.SLOTS)
    page, open_slots = D.render({k: f"v-{k}" for k in keys})
    assert not set(keys) & set(open_slots) and "v-cost_inr" in page and "v-saved_vs_baseline_inr" in page
    assert "min of the owner" not in page  # eval measures no minutes (the sim has no human): no estimate stands in
    page, _ = D.render({k: f"v-{k}" for k in keys} | {"owner_minutes": 3, "manual_minutes": 40})
    assert "min of the owner" in page


def test_competitor_slide_reads_sies_table_verbatim_or_claims_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(D, "COMPETITORS", tmp_path / "missing.md")
    page, open_slots = D.render({})
    assert "competitors" in open_slots and "Pactum" not in page
    f = tmp_path / "j.md"
    f.write_text("# x\n\n| Company | For whom | Source |\n|---|---|---|\n| ExampleCo | large buyers | https://example.com |\n\nafter\n")
    monkeypatch.setattr(D, "COMPETITORS", f)
    page, open_slots = D.render({})
    assert "competitors" not in open_slots and "<td>ExampleCo</td>" in page and ">example.com</td>" in page


def test_speaker_notes_for_the_talk_come_from_the_run_of_show():
    from molbhav.ui import deck_draft

    talk = deck_draft.pitch({"scale_order_inr": "₹X"})
    assert sorted(talk) == list(range(1, D.N_SLIDES + 1))
    assert "₹X" in talk[1]["say"] and "⟨F4" not in talk[1]["say"] and "(open: holdout_n)" in talk[4]["say"]
    nt = deck_draft.notes({}, {})
    assert len(nt) == D.N_SLIDES + 5 + 1 and nt[0]["say"] == deck_draft.pitch({})[1]["say"]


def test_competitor_slide_cites_sites_and_the_talk_reads_sies_line(tmp_path, monkeypatch):
    from molbhav.ui import deck_draft

    f = tmp_path / "j.md"
    f.write_text("| Company | For | Source |\n|---|---|---|\n| ExampleCo | big | https://www.example.com/a ; https://g2.com/x |\n"
                 "| Molbhav | small | docs/judge-qa.md |\n\n**Competitor line:** Others serve big firms.\n")
    monkeypatch.setattr(D, "COMPETITORS", f)
    page, _ = D.render({})
    assert "example.com, g2.com" in page and "https://www.example.com/a" not in page and "Others serve big firms." in page
    assert '<td class=me>small</td>' in page
    assert "Others serve big firms." in deck_draft.notes({}, {})[6]["say"]
    assert "Pactum-class autonomous negotiation, for a 5-person contractor" in page


def test_slide1_opens_on_the_numbers_and_the_landed_pick_is_a_frequency():
    page, _ = D.render({})
    first = page.split('<section class="slide', 2)[1]
    assert "⟨scale_order_inr⟩" in first and "⟨headline_not_cheapest⟩" in first and "⟨cost_inr⟩" in first
    assert "Illustration, not a measurement" in first and "⟨scale_assumption⟩" in first
    assert "landed_pick_saving" not in page  # one rupee headline; the landed pick is "x of N", never a second ₹ figure
    nums = {"scale_order_inr": "₹2,100", "headline_not_cheapest": "11 of 30", "cost_inr": "₹38", "saved_per_rupee": "₹55"}
    page, _ = D.render(nums)
    first = page.split('<section class="slide', 2)[1]
    assert "<b>₹2,100</b>" in first and "<b>11 of 30</b>" in first and "₹55 saved per ₹1" in first
    page, _ = D.render(nums | {"scale_month_inr": "₹8,400", "scale_year_inr": "₹1,00,800",
                               "scale_assumption_short": "Illustration: 4 orders a month, assumed (no survey)"})
    assert "₹8,400 a month, ₹1,00,800 a year. Illustration: 4 orders a month, assumed (no survey)." in page


def test_sie_depth_slide_reads_evals_object_and_names_no_model_without_it():
    page, open_slots = D.render({})
    s5 = page.split('<section class="slide')[5]
    assert "Superlinked SIE, in depth" in s5 and "sie_depth" in open_slots and "bge" not in s5
    d = {"models": 6, "calls": 41, "sie_share_pct": 83.0,
         "rows": [{"model": "BAAI/bge-m3", "calls": 9, "line": "item match: 61% → 97%", "source": "bench/results/x/TABLE.md"},
                  {"model": "google/gemma-4-31B-it", "calls": 7, "line": "no ablation row", "source": "bench/results/x/TABLE.md"}]}
    page, open_slots = D.render({"sie_depth": d})
    s5 = page.split('<section class="slide')[5]
    assert "2 SIE models, 41 calls, 83.0% of the model steps" in s5 and "<b>bge-m3</b>" in s5  # the title counts the table rows
    assert "item match: 61% → 97%" in s5 and "bench/results/x/TABLE.md" in s5 and "sie_depth" not in open_slots


def test_whatsapp_line_quotes_evals_probe_file():
    page, open_slots = D.render({})
    w = D._wa_probe().get("wa_probe")
    assert "Live on WhatsApp (Meta Cloud API test number)" in page and "only gate" not in page
    if w:
        assert f"security-tested ({w} checks)" in page and "wa_probe" not in open_slots


def test_talk_reads_sie_depth_counts_by_flat_names():
    from molbhav.ui import deck_draft

    talk = deck_draft.pitch({"sie_depth": {"models": 6, "calls": 41, "sie_share_pct": 83.0, "rows": []}})
    assert "6 models, 41 calls, 83.0% of the model steps" in talk[5]["say"]


def test_the_deck_never_carries_a_judge_link_or_code():
    """coord 2026-12-16: the published deck has fixed copy for the try-it slide; the live QR is only on /stage."""
    assert "supplier_link" not in D.SLOTS
    page, open_slots = D.render({"supplier_link": "https://judges.example.com/judge?t=secret"})
    assert "judges.example.com" not in page and "t=secret" not in page and "supplier_link" not in open_slots
    assert "Scan the QR on screen to play a supplier." in page and "<svg" not in page.split('class="slide end"')[1]


def test_bare_numbers_read_as_an_owner_would():
    from molbhav.ui.deck_finals import number

    assert number("scale_order_inr", 1058.0) == "₹1,058"
    assert number("scale_year_inr", 1234567.0) == "₹12,34,567"
    assert number("cost_inr", 0.08) == "₹0.08"  # never ₹0
    assert number("cost_usd", 0.0009) == "$0.0009" and number("cost_frontier_usd", 0.0) == "$0"
    assert number("owner_actions", 3.0) == "3" and number("saved_per_rupee", 185.0) == "₹185"


def test_the_judge_fix_and_breach_notes_stand_beside_their_figures():
    from molbhav.ui import deck_finals as d

    n = {"holdout_deals": 60, "holdout_n": 84, "bluffs_sent": 0, "limit_breaches": 3,
         "judge_fix_footnote": "Judge fixed after the run; before the fix: 57/84 deals.",
         "limit_breaches_note": "3 of 84 deals landed above the walk-away on true landed cost."}
    html = d.numbers_slide(d.Slots(n))
    assert "60 of 84<sup>1</sup>" in html and "0<sup>1</sup> unsupported" in html
    assert "<sup>1</sup> Judge fixed after the run" in html and "<b>Limits.</b> 3 of 84 deals" in html
    assert "past a limit" not in html  # eval's sentence, not ours
    bare = d.numbers_slide(d.Slots({k: n[k] for k in ("holdout_deals", "holdout_n", "bluffs_sent", "limit_breaches")}))
    assert "<sup>1</sup>" not in bare and "3 past a limit" in bare


def test_headline_names_its_engine_and_the_demo_engine_follows_final_day(monkeypatch):
    from molbhav.ui import deck_finals as d

    monkeypatch.setattr(d, "headline_engine", lambda: "all-SIE engine")
    n = {"holdout_deals": 60, "holdout_n": 84, "cost_inr": 0.08, "live_deals": "64 of 84", "live_cost_inr": 5.72}
    line = d.engines_line(d.Slots(n))
    assert line.startswith("<b>All-SIE engine</b> (SIE only, no frontier-model calls): 60 of 84 deals, ₹0.08 per negotiation")
    assert "<b>Frontier-drafting engine</b>: 64 of 84 deals, ₹5.72 per negotiation" in line
    import re
    eng = re.search(r'^LAUNCH_SETTINGS = \{[^}]*"engine": "([a-z-]+)"', d.FINAL_DAY.read_text(), re.MULTILINE).group(1)
    assert line.endswith(f"The live demo runs the {d.ENGINES[eng]}.")


def test_slide4_gives_each_arm_its_own_denominator():
    """coord 2026-12-19: 60 vs 22 would compare 84 negotiations with 56; each side carries its denominator."""
    d = D
    n = {"holdout_deals": 60, "holdout_n": 84, "baseline_deals": "22 of 56"}
    html = d.numbers_slide(d.Slots(n))
    assert "60 of 84 <small>vs</small> 22 of 56" in html
    n.update(holdout_deals_rate="60 of 84 (71%)", baseline_deals_rate="22 of 56 (39%)", repeats_note="2 vs 3 repeats.")
    html = d.numbers_slide(d.Slots(n))
    assert "71% <small>vs</small> 39%<sup>2</sup>" in html and "<sup>2</sup> 2 vs 3 repeats." in html
    assert "60 of 84 against 22 of 56" in html  # both denominators stay on the card, under the rates


def test_the_published_deck_never_shows_a_slot_chip():
    """coord 2026-12-20: the deck is public, so an open number reads as plain words, never a ⟨slot⟩ chip."""
    page, open_slots = D.render({}, public=True)
    assert open_slots and 'class="ph"' not in page and "⟨" not in page
    assert D.PENDING in page


def test_the_sie_table_leaves_out_frontier_escalations(tmp_path):
    import json
    recs = [{"model": "google/gemma-4-31B-it", "call": "intent", "serverless": True, "latency_s": 1.0},
            {"model": "frontier", "call": "extract-cascade", "reader": "frontier (escalated)", "latency_s": 7.0}]
    u = tmp_path / "sie_usage.jsonl"
    u.write_text("\n".join(json.dumps(r) for r in recs) + "\n")
    assert [r["model"] for r in D._sie_rows(u)] == ["google/gemma-4-31B-it"]


def test_the_session_line_leaves_out_frontier_escalations():
    from molbhav.ui.deck_finals import _card_line

    card = {"by_model": [{"model": "a", "calls": 70}, {"model": "b", "calls": 30},
                         {"model": "frontier", "calls": 6}],
            "frontier_steps": 25, "credits": 2056, "usd": 0.0206,
            "line": "This negotiation: 106 SIE calls, 80.9% ..."}
    line = _card_line(card)
    assert line.startswith("This negotiation: 100 SIE calls, 80.0% of the steps done by SIE, 2056 credits ($0.021)")
    assert _card_line({"by_model": [{"model": "a", "calls": 3}], "line": "x"}) == "x"
