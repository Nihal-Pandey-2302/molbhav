import json

from molbhav.ui import deck_finals as D


def test_every_number_is_a_slot_until_its_file_exists():
    page, open_slots = D.render({})
    assert page.count('<section class="slide') == 9  # FH43: nine, never-do is slide 7
    assert "7 / 9" in page and "What Molbhav checks before acting" in page and "One screen: who offered" not in page
    assert set(open_slots) <= set(D.SLOTS) and "holdout_deals" in open_slots
    assert 'class="ph"' in page


def test_slots_fill_from_the_numbers_file_and_evidence_is_quoted_verbatim():
    _page, open_slots = D.render({k: 7 for k in D.SLOTS})
    assert set(open_slots) <= {"sie_models"}  # the SIE table reads its own usage file, nothing else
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
    assert "3 SIE models in one negotiation" in page and "sie_models" not in open_slots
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
    notes = [{"say": f"slide {i}", "click": "x" if i == 3 else None} for i in range(1, 11)]
    page, open_slots = D.render(nums, draft="DRAFT · test", notes=notes, sources=src)
    assert page.count('data-draft="DRAFT · test"') == 10  # nine slides and the appendix
    assert page.count('<aside class="notes">') == 10 and "Click: x" in page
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
    assert "2 SIE models in one negotiation" in D.render({}, usage=u)[0]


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
