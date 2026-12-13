from molbhav.sie import lang_check as lc


def no_model(monkeypatch):
    def boom(*a, **k):
        raise lc.llm.ChatUnavailable("off")

    monkeypatch.setattr(lc.llm, "chat_text", boom)


def test_script_mismatch_blocks_without_a_model(monkeypatch):
    no_model(monkeypatch)
    ok, _got, how = lc.language_check("Please confirm the delivery date for Friday.", "hi")
    assert not ok and how == "script mismatch"
    assert not lc.language_check("कृपया शुक्रवार तक डिलीवरी कन्फर्म करें।", "en")[0]


def test_own_language_and_short_text_pass(monkeypatch):
    no_model(monkeypatch)
    assert lc.language_check("कृपया अपना जीएसटी नंबर भेजिए ताकि पीओ बनाया जा सके।", "hi")[0]
    assert lc.language_check("Rs 55,200", "mr")[0]
    assert lc.language_check("Kal tak bhej dijiye, rate 55,200 final hai.", "hinglish")[0]


def test_same_script_mismatch_goes_to_gemma_and_is_overridden_by_also(monkeypatch):
    monkeypatch.setattr(lc.llm, "chat_text", lambda *a, **k: "english")
    assert not lc.language_check("Pichhli baar 15 din credit mila tha, is baar bhi wahi chalega?", "hinglish")[0]
    assert lc.language_check("Pichhli baar 15 din credit mila tha, is baar bhi wahi chalega?", "en")[0] is not None
    monkeypatch.setattr(lc.llm, "chat_text", lambda *a, **k: "hinglish")
    assert lc.language_check("Please confirm the delivery and send the GSTIN today itself ok", "hinglish", also=("en",))[0]


def test_owner_authored_text_skips_the_language_rule(monkeypatch):
    from molbhav.sie import guard as g

    monkeypatch.setenv("MOLBHAV_GUARD_MODEL", "")
    monkeypatch.setattr(g, "Sie", lambda *a, **k: type("S", (), {"extract": lambda *a, **k: {"classifications": [{"label": g.SAFE, "score": 0.99}]}})())
    t = "Bhaiya, delivery Friday tak pakka ho to batao."
    assert g.screen(t, "mr", owner=False)[1] == "block"  # an agent draft in Hinglish on a Marathi thread
    assert g.screen(t, "mr", owner=True)[1] == "pass"
