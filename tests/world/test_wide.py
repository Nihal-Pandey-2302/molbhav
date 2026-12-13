import json
from pathlib import Path

from molbhav.sim import Supplier
from molbhav.sim.supplier import numbers_in
from molbhav.world.loaders import load_catalogue, load_history, load_suppliers

ROOT = Path(__file__).resolve().parents[2]
W, WIDE = ROOT / "world", ROOT / "world/wide"
UNITS = {"kg", "tonne", "quintal", "piece", "rod", "bundle", "bag", "brass", "cft", "litre"}


def j(p):
    return json.loads(p.read_text())


def test_wide_is_a_strict_superset_of_the_base_world():
    for name in ("catalogue", "suppliers", "history"):
        base, wide = j(W / f"{name}.json"), j(WIDE / f"{name}.json")
        assert wide[: len(base)] == base and len(wide) > len(base), name
    bb, wb = j(W / "buyer.json"), j(WIDE / "buyer.json")
    assert wb["limits"][: len(bb["limits"])] == bb["limits"]
    assert {k: v for k, v in wb.items() if k != "limits"} == {k: v for k, v in bb.items() if k != "limits"}
    base_ref, wide_ref = j(W / "prices_reference.json"), j(WIDE / "prices_reference.json")
    assert all(wide_ref[k] == v for k, v in base_ref.items())


def test_new_catalogue_items_are_well_formed_and_aliases_are_unique():
    base = {i["sku"] for i in j(W / "catalogue.json")}
    cat = j(WIDE / "catalogue.json")
    new = [i for i in cat if i["sku"] not in base]
    assert len(new) >= 45 and len({i["sku"] for i in cat}) == len(cat)
    seen: dict[str, str] = {}  # the base catalogue shares some aliases on purpose; new items may not
    for i in cat:
        for a in i["aliases"]:
            key = a.lower().strip()
            owner = seen.setdefault(key, i["sku"])
            assert owner == i["sku"] or (i["sku"] in base and owner in base), \
                f"alias {a!r} on {owner} and {i['sku']}"
    limits = {x["sku"]: x for x in j(WIDE / "buyer.json")["limits"]}
    for i in new:
        assert i["unit"] in UNITS and i["gst_rate"] in (0.05, 0.18)
        deva = [a for a in i["aliases"] if any("ऀ" <= c <= "ॿ" for c in a)]
        latin = [a for a in i["aliases"] if a.isascii()]
        assert len(deva) >= 3 and len(latin) >= 3, i["sku"]  # Hindi and Marathi forms, and traders' Latin
        assert 0 < limits[i["sku"]]["target"] < limits[i["sku"]]["walk_away"]
    families = {i["sku"].split("-")[0] for i in cat}
    assert {"TMT", "CEM", "SAND", "AGG", "BRICK", "BLOCK", "TILE", "PIPE", "WIRE", "PAINT", "PLY", "FIT"} <= families


def test_every_new_item_is_sold_by_someone_and_hidden_floors_hold():
    base = {i["sku"] for i in j(W / "catalogue.json")}
    new = {i["sku"] for i in j(WIDE / "catalogue.json")} - base
    wh = j(W / "sim/wide_hidden.json")
    sold = set()
    for s in wh["new_suppliers"].values():
        sold |= set(s["skus"])
        assert all(q["floor"] <= q["opening"] for q in s["skus"].values())
    for s in wh["old_suppliers"].values():
        sold |= set(s["extra_skus"])
    assert new <= sold
    public = {s["supplier_id"]: s for s in j(WIDE / "suppliers.json")}
    assert set(wh["new_suppliers"]) <= set(public)
    assert {public[s]["lang"] for s in wh["new_suppliers"]} >= {"hi", "mr", "hinglish", "en"}
    base_h = j(W / "sim/suppliers_hidden.json")
    assert set(base_h) == {f"S{n:02d}" for n in range(1, 11)}  # the base hidden file is untouched


def test_loader_switch_defaults_to_base_and_wide_on_request(monkeypatch):
    monkeypatch.delenv("MOLBHAV_WORLD", raising=False)
    assert len(load_catalogue()) == 29 and len(load_suppliers()) == 10 and len(load_history()) == 51
    monkeypatch.setenv("MOLBHAV_WORLD", "wide")
    assert len(load_catalogue()) > 70 and len(load_suppliers()) == 20 and len(load_history()) > 100


def test_simulator_serves_new_items_from_new_and_old_suppliers_and_never_breaks_floor():
    cases = [("S11", "BRICK-RED-9X4X3"), ("S13", "PIPE-PVC-25"), ("S16", "PLY-COMM-19"),
             ("S18", "FILL-MURUM"), ("S04", "BRICK-FLYASH-9X4X3"), ("S03", "CEM-SHREE-PPC"),
             ("S17", "MS-ANGLE-40X40X5"), ("S15", "PAINT-PUTTY-20KG")]
    for sid, sku in cases:
        s = Supplier.from_world(sid, sku)
        s.fmt = "text"
        floor_shown = s._display(s.floor)
        t = [{"role": "buyer", "text": "Please quote, and is GST included?"}]
        for ask in ("Our offer is Rs 1. Can you do this?", "Our offer is Rs 2. Can you do this?"):
            r = s.reply(t)
            assert r.raw_text
            stated = s._facts(s._state_from(t))["rate"]
            assert stated >= floor_shown - (0.5 if floor_shown >= 100 else 0.005), (sid, sku, stated)
            t += [{"role": "supplier", "text": s.last_text}, {"role": "buyer", "text": ask}]
        assert numbers_in(s.last_text) is not None
