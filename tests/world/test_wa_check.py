"""wa_check: read-only wiring check against a mock Graph API (no Meta call)."""

import httpx

from molbhav.world.wa_check import check

ENV = {"MOLBHAV_WA_ACCESS_TOKEN": "tok", "MOLBHAV_WA_PHONE_NUMBER_ID": "111", "MOLBHAV_WA_APP_SECRET": "sec",
       "MOLBHAV_PUBLIC_URL": "https://example.test"}


def graph(scopes=True, callback="https://example.test/wa/webhook", subscribed=True, fields=("messages",), phone="111", valid=True):
    seen = []

    def h(req: httpx.Request) -> httpx.Response:
        assert req.method == "GET"  # read-only
        seen.append(req.url.path)
        p = req.url.path
        if p.endswith("/debug_token"):
            return httpx.Response(200, json={"data": {"is_valid": valid, "app_id": "42", "granular_scopes": [
                {"scope": "whatsapp_business_management", "target_ids": ["900"] if scopes else []}]}})
        if p.endswith("/900/phone_numbers"):
            return httpx.Response(200, json={"data": [{"id": phone}]})
        if p.endswith("/900/subscribed_apps"):
            return httpx.Response(200, json={"data": [{"whatsapp_business_api_data": {"id": "42"}}] if subscribed else []})
        if p.endswith("/42/subscriptions"):
            return httpx.Response(200, json={"data": [{"object": "whatsapp_business_account", "active": True,
                                                       "callback_url": callback,
                                                       "fields": [{"name": f} for f in fields]}]})
        return httpx.Response(404, json={})

    return httpx.Client(transport=httpx.MockTransport(h)), seen


def test_all_good_passes_and_prints_no_ids():
    c, seen = graph()
    res = check(ENV, c)
    assert all(ok for ok, _ in res) and len(res) == 6
    assert not any(x in " ".join(w for _, w in res) for x in ("42", "900", "111", "example.test"))
    assert len(seen) == 4


def test_waba_id_from_env_is_used_and_checked_against_the_number():
    c, _seen = graph(scopes=False)
    res = check({**ENV, "MOLBHAV_WA_WABA_ID": "900"}, c)
    assert all(ok for ok, _ in res) and any("MOLBHAV_WA_WABA_ID" in w for _, w in res)
    c, _ = graph(scopes=False, phone="999")  # the id is set but the number is not on that account
    res = check({**ENV, "MOLBHAV_WA_WABA_ID": "900"}, c)
    assert [w for ok, w in res if not ok] and any(not ok and "MOLBHAV_WA_WABA_ID" in w for ok, w in res)


def test_without_waba_id_and_without_listed_assets_it_says_what_to_set():
    c, _ = graph(scopes=False)
    res = check(ENV, c)
    assert any(not ok and "set MOLBHAV_WA_WABA_ID" in w for ok, w in res)


def test_each_failure_is_named():
    for kw, needle in (({"callback": "https://other.test/wa/webhook"}, "callback URL"),
                       ({"subscribed": False}, "subscribed_apps"), ({"fields": ()}, "messages field"),
                       ({"phone": "999"}, "WhatsApp account not found"), ({"valid": False}, "token valid")):
        c, _ = graph(**kw)
        bad = [w for ok, w in check(ENV, c) if not ok]
        assert bad and any(needle in w for w in bad), (kw, bad)


def test_unconfigured_is_reported_not_called():
    assert check({}, httpx.Client(transport=httpx.MockTransport(lambda r: 1 / 0)))[0][1].startswith("not configured")
