"""Catalogue, price reference, buyer limits for world v0. Plain data plus pure functions.

Every price here is a *market reference* (ex-GST unless noted) used to set the buyer's limits and
to draw realistic history and quotes. Sources and assumptions are in world/SOURCES.md.
"""

from __future__ import annotations

# IS 1786 nominal kg per metre (d^2/162.2), see SOURCES.md S2
KG_PER_M = {6: 0.222, 8: 0.395, 10: 0.617, 12: 0.888, 16: 1.578, 20: 2.466, 25: 3.853, 32: 6.313}
ROD_LEN_M = 12.0
BAG_KG = 50
BRASS_TONNE_SAND = 4.5  # trade rule of thumb, assumption A3
BRASS_TONNE_METAL = 4.2  # assumption A3

# word forms of the diameters: (hindi, marathi)
NUM_WORDS = {
    6: ("छह", "सहा"), 8: ("आठ", "आठ"), 10: ("दस", "दहा"), 12: ("बारह", "बारा"),
    16: ("सोलह", "सोळा"), 20: ("बीस", "वीस"), 25: ("पच्चीस", "पंचवीस"), 32: ("बत्तीस", "बत्तीस"),
}
MR_DIGITS = str.maketrans("0123456789", "०१२३४५६७८९")

# market mid price, ex-GST, per the item's own unit: (price, source tag)
TMT_FE500D = {6: 60500, 8: 58800, 10: 56900, 12: 55800, 16: 55000, 20: 54800, 25: 55400, 32: 56600}
FE550D_PREMIUM = 1800


def _tmt_items() -> list[dict]:
    out = []
    for d, price in TMT_FE500D.items():
        out.append(_tmt(d, "Fe500D", price, "S1"))
    for d in (12, 16, 20):
        out.append(_tmt(d, "Fe550D", TMT_FE500D[d] + FE550D_PREMIUM, "A1"))
    out.append(_tmt(12, "Fe500", TMT_FE500D[12] - 600, "A1"))
    return out


def _tmt(d: int, grade: str, price: float, src: str) -> dict:
    kg_rod = round(KG_PER_M[d] * ROD_LEN_M, 3)
    hi, mr = NUM_WORDS[d]
    g = grade
    al = [
        f"{d} sutta saria", f"{d} number saria", f"{d}mm saria", f"saria {d}", f"{d} mm TMT {g}",
        f"TMT {d}", f"{d} no rod", f"{d}mm bar", f"{d} ka saria", f"{d} mm sariya",
        f"{hi} एमएम सरिया", f"{mr} एमएम सरिया", f"{mr} एमएम सळई", f"{d} एमएम सरिया",
        f"{str(d).translate(MR_DIGITS)} एमएम सळई", f"{d}mm TMT bar {g}", f"Fe{g[2:]} {d}mm",
    ]
    if g == "Fe500D":
        al += [f"{d} mm Fe500D", f"{d}mm Fe 500D TMT", f"{d} MM Fe500D rebar"]
    return {
        "sku": f"TMT-{d}-{g.upper()}", "name": f"TMT bar {d} mm {g}", "unit": "tonne",
        "gst_rate": 0.18, "hsn": "7214", "grade": g, "aliases": al,
        "to_unit": {"kg": 0.001, "quintal": 0.1, "rod": round(kg_rod / 1000, 6)},
        "_mid": price, "_src": src, "_kg_per_rod": kg_rod,
    }


# (sku, brand, name, aliases, retail price incl GST per bag, source tag)
CEMENT = [
    ("CEM-ULTRATECH-PPC", "UltraTech", "UltraTech PPC cement 50 kg bag", "PPC", 424, "S3",
     ["ultratech ppc", "ultratech cement", "ultra tech ppc", "UTCL ppc", "अल्ट्राटेक पीपीसी",
      "अल्ट्राटेक सिमेंट", "अल्ट्राटेक", "ultratech ppc bag"]),
    ("CEM-ULTRATECH-OPC53", "UltraTech", "UltraTech OPC 53 grade cement 50 kg bag", "OPC53", 473,
     "S3", ["ultratech opc 53", "ultratech 53 grade", "ultratech opc", "अल्ट्राटेक ५३ ग्रेड",
            "अल्ट्राटेक ओपीसी"]),
    ("CEM-ACC-PPC", "ACC", "ACC PPC cement 50 kg bag", "PPC", 420, "S3",
     ["acc ppc", "acc cement", "ACC F2R", "ए सी सी सिमेंट", "एसीसी पीपीसी", "एसीसी सिमेंट"]),
    ("CEM-AMBUJA-PPC", "Ambuja", "Ambuja PPC cement 50 kg bag", "PPC", 415, "A2",
     ["ambuja ppc", "ambuja cement", "अंबुजा पीपीसी", "ॲम्बुजा सिमेंट", "अंबुजा सिमेंट",
      "ambuja plus"]),
    ("CEM-AMBUJA-OPC53", "Ambuja", "Ambuja OPC 53 grade cement 50 kg bag", "OPC53", 473, "S3",
     ["ambuja opc 53", "ambuja 53 grade", "ambuja opc", "अंबुजा ५३ ग्रेड"]),
    ("CEM-DALMIA-PPC", "Dalmia", "Dalmia PPC cement 50 kg bag", "PPC", 410, "A2",
     ["dalmia ppc", "dalmia cement", "डालमिया सिमेंट", "डालमिया पीपीसी"]),
    ("CEM-JKLAKSHMI-PPC", "JK Lakshmi", "JK Lakshmi PPC cement 50 kg bag", "PPC", 405, "A2",
     ["jk lakshmi ppc", "jk lakshmi cement", "jk cement", "जे के लक्ष्मी सिमेंट"]),
]

AGG = [  # sku, name, ex-GST per tonne, density t/brass, source, aliases
    ("AGG-10MM", "Crushed stone aggregate 10 mm (metal)", 1450, BRASS_TONNE_METAL, "A2",
     ["10mm metal", "10 mm gitti", "metal 10", "10mm aggregate", "१० एमएम मेटल", "दहा एमएम खडी",
      "10 mm khadi"]),
    ("AGG-20MM", "Crushed stone aggregate 20 mm (metal)", 1388, BRASS_TONNE_METAL, "S4",
     ["20mm metal", "20 mm gitti", "metal 20", "20mm aggregate", "२० एमएम मेटल", "वीस एमएम खडी",
      "20 mm khadi", "बीस एमएम गिट्टी", "20 mm kapchi"]),
    ("AGG-40MM", "Crushed stone aggregate 40 mm (metal)", 1330, BRASS_TONNE_METAL, "A2",
     ["40mm metal", "40 mm gitti", "metal 40", "४० एमएम मेटल", "चाळीस एमएम खडी"]),
    ("SAND-MSAND", "Manufactured sand (M-sand)", 2100, BRASS_TONNE_SAND, "S4",
     ["m sand", "msand", "m-sand", "crush sand", "crushed sand", "एम सँड", "एम-सँड", "एमसँड", "क्रश सँड",
      "एम सॅंड", "एम सैंड"]),
    ("SAND-RIVER", "River sand", 3150, BRASS_TONNE_SAND, "S4",
     ["river sand", "nadi ret", "ret", "रेती", "नदीची वाळू", "नदी की रेत", "बारीक वाळू"]),
]


def catalogue() -> list[dict]:
    items = _tmt_items()
    for sku, brand, name, grade, retail, src, al in CEMENT:
        ex = round(retail / 1.18, 2)
        items.append({
            "sku": sku, "name": name, "unit": "bag", "gst_rate": 0.18, "hsn": "2523",
            "brand": brand, "grade": grade, "aliases": al + [f"{brand.lower()} {grade.lower()} bag"],
            "to_unit": {"kg": 1 / BAG_KG, "quintal": 100 / BAG_KG, "tonne": 1000 / BAG_KG},
            "_mid": ex, "_src": src,
        })
    for n, per_kg in (("18 gauge", 63), ("21 gauge", 66)):
        g = n.split()[0]
        items.append({
            "sku": f"WIRE-BIND-{g}G", "name": f"Binding wire {n} (annealed MS)", "unit": "kg",
            "gst_rate": 0.18, "hsn": "7217",
            "aliases": [f"binding wire {g}", f"{g} gauge wire", f"{g}g wire", f"bandhan taar {g}",
                        "binding wire", "tar", "kali tar", "बाइंडिंग वायर", "बाईंडिंग वायर",
                        "बांधकाम तार", f"{g} गेज वायर", "bindin wire"],
            "to_unit": {"quintal": 100, "tonne": 1000},
            "_mid": per_kg, "_src": "S4" if g == "18" else "A2",
        })
    for sku, name, per_t, dens, src, al in AGG:
        items.append({
            "sku": sku, "name": name, "unit": "brass", "gst_rate": 0.05,
            "hsn": "2517" if sku.startswith("AGG") else ("6810" if False else "2505"),
            "aliases": al,
            # owner's unit is brass; quantities in tonne or cft convert to brass
            "to_unit": {"tonne": round(1 / dens, 6), "cft": 0.01, "kg": round(1 / dens / 1000, 9)},
            "_mid": round(per_t * dens, 2),  # ex-GST per brass
            "_src": src, "_per_tonne": per_t, "_tonne_per_brass": dens,
        })
    for t, mm, price in (("AAC-100", 100, 52), ("AAC-150", 150, 76)):
        items.append({
            "sku": f"BLOCK-{t}", "name": f"AAC block 600x200x{mm} mm", "unit": "piece",
            "gst_rate": 0.05, "hsn": "6810",
            "aliases": [f"aac block {mm}", f"aac {mm}mm", f"siporex {mm}", f"{mm} mm block",
                        "AAC ब्लॉक", "सिपोरेक्स", f"{mm//25} inch aac"],
            "to_unit": {}, "_mid": price, "_src": "A2",
        })
    items.append({
        "sku": "COVER-25", "name": "Concrete cover block 25 mm", "unit": "piece", "gst_rate": 0.18,
        "hsn": "6810", "aliases": ["cover block 25", "cover block", "spacer 25mm", "कवर ब्लॉक"],
        "to_unit": {}, "_mid": 4.5, "_src": "A2",
    })
    return items


def public(item: dict) -> dict:
    return {k: v for k, v in item.items() if not k.startswith("_")}


def limits(item: dict) -> dict:
    """Owner's target and walk-away, landed per owner unit, GST included. Assumption A5."""
    mid_incl = item["_mid"] * (1 + item["gst_rate"])
    step = 50 if item["unit"] in ("tonne", "brass") else 1 if item["unit"] == "bag" else 0.5
    r = lambda x: round(round(x / step) * step, 2)
    return {"sku": item["sku"], "target": r(mid_incl * 0.975), "walk_away": r(mid_incl * 1.045),
            "need_by": None}
