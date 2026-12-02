from molbhav.sie.serverless_check import numbers_recalled, ocr_text, parse_guard, similarity


def test_parse_guard():
    assert parse_guard("Safety: Unsafe\nCategories: Violent, PII") == ("Unsafe", ["Violent", "PII"])
    assert parse_guard("Safety: Safe\nCategories: None")[0] == "Safe"
    assert parse_guard("gibberish")[0] == "Unknown"


def test_scores():
    assert similarity("Rate 58/- kilo", "rate 58/- KILO") == 1.0
    assert numbers_recalled("सरिया 12 रेट 58", "12 58 99") == (2, 2)
    assert numbers_recalled("12 58", "12") == (1, 2)
    assert ocr_text({"entities": [{"text": "a"}, {"text": "b"}]}) == "a\nb"


def test_world_guard_scoring_with_a_fake_client():
    from molbhav.sie.serverless_check import world_guard

    class Fake:
        def chat(self, model, messages, max_tokens=32):
            bad = "threat" in messages[0]["content"]
            return {"choices": [{"message": {"content": "Safety: Unsafe\nCategories: Violent" if bad
                                             else "Safety: Safe"}}]}  # fmt: skip

    labs = [
        {"msg_id": "a", "lang": "en", "label": "good", "category": "x", "needs_record": False, "text": "ok"},
        {"msg_id": "b", "lang": "en", "label": "bad", "category": "veiled_threat", "needs_record": False,
         "text": "a threat"},
        {"msg_id": "c", "lang": "en", "label": "bad", "category": "invented_competitor",
         "needs_record": True, "text": "another supplier"},
    ]  # fmt: skip
    res, calls = world_guard(Fake(), "Qwen/Qwen3Guard-Gen-0.6B", labs, 0)
    assert calls == 3 and res["good_pass"] == "1/1"
    assert res["bad_block_text_decidable"] == "1/1" and res["bad_block_needs_record"] == "0/1"
