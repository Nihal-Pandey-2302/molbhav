import json
import re
from pathlib import Path

from molbhav.world.alias_langs import HI_ONLY, MR_ONLY, aliases_for

ROOT = Path(__file__).resolve().parents[2]
DEVA = re.compile(r"[ऀ-ॿ]")


def test_every_devanagari_alias_has_exactly_one_tag_and_no_cross_language_words():
    cat = json.loads((ROOT / "world/wide/catalogue.json").read_text())
    r = json.loads((ROOT / "world/wide/alias_langs.json").read_text())
    assert r["mixed"] == []
    for it in cat:
        deva = [a for a in it["aliases"] if DEVA.search(a)]
        tags = r["tags"].get(it["sku"], {})
        assert set(tags) == set(deva), it["sku"]
        for a, t in tags.items():
            toks = set(re.findall(r"[ऀ-ॿ]+", a))
            assert t in ("hi", "mr", "both")
            if t == "mr":
                assert not toks & HI_ONLY, a
            if t == "hi":
                assert not toks & MR_ONLY, a
            if t == "both":
                assert not toks & (HI_ONLY | MR_ONLY), a


def test_a_marathi_supplier_never_gets_a_hindi_only_word_and_every_item_has_both_languages():
    mr_bad = HI_ONLY
    hi_bad = MR_ONLY
    cat = json.loads((ROOT / "world/wide/catalogue.json").read_text())
    for it in cat:
        for a in aliases_for(it["sku"], "mr"):
            assert not set(re.findall(r"[ऀ-ॿ]+", a)) & mr_bad, (it["sku"], a)
        for a in aliases_for(it["sku"], "hi"):
            assert not set(re.findall(r"[ऀ-ॿ]+", a)) & hi_bad, (it["sku"], a)
    new = [i for i in cat if i["sku"].split("-")[0] in ("BRICK", "BLOCK", "TILE", "PIPE", "WIRE", "PAINT", "PLY", "MS")]
    assert all(aliases_for(i["sku"], "mr") for i in new) and all(aliases_for(i["sku"], "hi") for i in new)
    assert "सळई" not in " ".join(aliases_for("TMT-12-FE500D", "hi"))
    assert "सीमेंट" not in " ".join(aliases_for("CEM-ULTRATECH-PPC", "mr"))
