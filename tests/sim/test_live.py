import os

from molbhav.contracts import OutboundMessage
from molbhav.sim import Supplier
from molbhav.sim.supplier import numbers_in, sellers_of
from molbhav.world.runtime import live_sims


def out(t, sid="S01"):
    return OutboundMessage(out_id="o", thread_id="T", supplier_id=sid, lang="en", text=t,
                           purpose="ask")


def test_sellers_of_covers_base_new_and_extra_suppliers():
    assert {"S13", "S19"} <= set(sellers_of("PIPE-PVC-25"))
    assert "S04" in sellers_of("BRICK-FLYASH-9X4X3")  # an old supplier's extra SKU
    assert "S01" in sellers_of("TMT-12-FE500D")


def test_live_sims_modes_and_humans():
    r = live_sims("PIPE-PVC-25", modes={"S19": "human"}, backend="scripted", mix=0.0)
    assert r["humans"] == ["S19"] and set(r["sims"]) == {"S13"} and r["supplier_ids"] == ["S13", "S19"]
    first = r["sims"]["S13"].reply(out("25 mm PVC pipe 100 pieces, rate?", "S13"), "2026-12-13T10:00:00+05:30")
    assert first.kind == "text" and first.thread_id == "T" and numbers_in(first.raw_text)


def test_rich_replies_come_now_and_then_never_first_and_are_seeded(tmp_path):
    def kinds(seed):
        s = Supplier.from_world("S04", "TMT-12-FE500D", mix=0.6, seed=seed, out_dir=tmp_path)
        t, ks = [], []
        for i in range(8):
            t.append({"role": "buyer", "text": f"Our offer is Rs {54000 - i}. Can you do this?"})
            ks.append(s.reply(t).kind)
            t.append({"role": "supplier", "text": s.last_text})
        return ks

    a = kinds(3)
    assert a == kinds(3) and a[0] == "text"
    assert set(a) <= {"text", "pdf", "photo"}  # Hindi voice is dev-only licence: not used live
    assert any(k != "text" for k in a) and a.count("text") >= 2


def test_model_failure_falls_back_to_the_template_and_floor_holds(monkeypatch):
    s = Supplier.from_world("S01", "TMT-12-FE500D", backend="anthropic")
    s.fmt = "text"

    def boom(system, msgs):
        raise TimeoutError("api down")

    monkeypatch.setattr(s, "_haiku", boom)
    t = [{"role": "buyer", "text": "Our offer is Rs 1000. Can you do this?"}]
    r = s.reply(t)
    assert r.kind == "text" and s.last_source == "template"
    assert s._facts(s._state_from(t))["rate"] >= s.floor


def test_model_wording_below_floor_is_refused(monkeypatch):
    s = Supplier.from_world("S01", "TMT-12-FE500D", backend="anthropic")
    s.fmt = "text"
    monkeypatch.setattr(s, "_haiku", lambda system, msgs: "Ok sir, Rs 40,000 per ton, final.")
    t = [{"role": "buyer", "text": "Quote please."}]
    s.reply(t)
    assert s.last_source == "template" and "40,000" not in s.last_text


def test_api_key_loader_never_prints(monkeypatch, capsys, tmp_path):
    from molbhav.sim import supplier as sp

    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setattr(sp, "ROOT", tmp_path)
    (tmp_path / ".env").write_text("ANTHROPIC_API_KEY='sk-test-123'\n")
    sp._ensure_api_key()
    assert os.environ["ANTHROPIC_API_KEY"] == "sk-test-123"
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    cap = capsys.readouterr()
    assert "sk-test" not in cap.out + cap.err


def test_rich_reply_file_matches_its_kind(tmp_path):
    """The kind picked by `mix` decides the file: a 'pdf' reply is a PDF, a 'photo' a JPEG."""
    s = Supplier.from_world("S04", "TMT-12-FE500D", mix=1.0, seed=5, out_dir=tmp_path)
    t, seen = [], set()
    for i in range(10):
        t.append({"role": "buyer", "text": f"Our offer is Rs {54000 - i}. Can you do this?"})
        r = s.reply(t)
        t.append({"role": "supplier", "text": s.last_text})
        if r.kind != "text":
            ext = {"pdf": ".pdf", "photo": ".jpg", "voice": ".ogg"}[r.kind]
            assert r.raw_path.endswith(ext), (r.kind, r.raw_path)
            seen.add(r.kind)
    assert seen == {"pdf", "photo"}  # no voice for Hindi unless hi_voice is set
