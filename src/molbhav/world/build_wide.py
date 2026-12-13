"""Wide world (FW1): the base world plus what a small contractor buys beyond steel and cement.

Run: uv run python -m molbhav.world.build_wide

Writes world/wide/{catalogue,suppliers,history,buyer,prices_reference}.json and
world/sim/wide_hidden.json. The base files (world/*.json, world/sim/suppliers_hidden.json) are NOT
touched: every existing id, row and scenario stays as it was. The wide set is a strict superset:
base items first, in order, unchanged; then new items. Select it with MOLBHAV_WORLD=wide (see
loaders.py); the default stays the base world, so measured behaviour does not change.

New: bricks and blocks, tiles and adhesive, pipes and fittings, copper wire, paint and putty,
plywood and shuttering, MS sections, nails and welding rod, plaster sand, GSB, murum, two more
cement brands; 10 new suppliers with hidden floors and personas; 60+ new history orders.
Prices are assumptions around the few public figures found (see world/SOURCES.md, section FW1).
Deterministic (seed 20261213).
"""

from __future__ import annotations

import json
import random
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
WORLD = ROOT / "world"
WIDE = WORLD / "wide"
SEED = 20261213
DEV = str.maketrans("0123456789", "०१२३४५६७८९")

# number words for sizes: (hindi, marathi)
NW = {20: ("बीस", "वीस"), 25: ("पच्चीस", "पंचवीस"), 32: ("बत्तीस", "बत्तीस"),
      40: ("चालीस", "चाळीस"), 50: ("पचास", "पन्नास"), 12: ("बारह", "बारा"), 19: ("उन्नीस", "एकोणीस"),
      6: ("छह", "सहा"), 4: ("चार", "चार"), 8: ("आठ", "आठ"), 10: ("दस", "दहा"), 15: ("पंद्रह", "पंधरा")}

# sku, name, unit, gst, hsn, mid_ex_gst, source, extra, aliases
# source: "S" = a public figure was found (see SOURCES.md FW1), "A" = assumption
ITEMS: list[dict] = []


def add(sku, name, unit, gst, hsn, mid, src, aliases, **extra):
    ITEMS.append({"sku": sku, "name": name, "unit": unit, "gst_rate": gst, "hsn": hsn, "_mid": mid,
                  "_src": src, "aliases": aliases, **extra})


# ---- bricks and blocks (per piece)
add("BRICK-RED-9X4X3", "Red clay brick 9x4x3 in, first class", "piece", 0.05, "6901", 9.0, "S",
    ["red brick", "lal eent", "eent", "clay brick", "first class brick", "9x4x3 brick", "red bricks 9 inch",
     "लाल ईंट", "ईंट", "मातीची वीट", "लाल वीट", "वीट", "भट्टीची वीट"])
add("BRICK-FLYASH-9X4X3", "Fly ash brick 230x110x75 mm", "piece", 0.05, "6815", 6.2, "S",
    ["fly ash brick", "flyash eent", "fly ash bricks", "flyash brick", "fa brick", "230x110x75 brick",
     "फ्लाई ऐश ईंट", "फ्लाय ऍश वीट", "फ्लायअॅश वीट", "फ्लाई ऐश ब्रिक"])
for inch, mid in ((4, 31.0), (6, 41.0), (8, 54.0)):
    hi_n, mr_n = NW[inch]
    add(f"BLOCK-HOLLOW-{inch}", f"Concrete hollow block {inch} inch (400x200x{inch * 25} mm)", "piece", 0.05,
        "6810", mid, "A",
        [f"hollow block {inch} inch", f"{inch} inch hollow block", f"{inch}'' hollow block",
         f"concrete block {inch} inch", f"solid hollow block {inch}", f"{inch} inch concrete block",
         f"{hi_n} इंच हॉलो ब्लॉक", f"{inch} इंच होलो ब्लॉक", f"{mr_n} इंच पोकळ ब्लॉक",
         f"{inch} इंच कॉंक्रीट ब्लॉक".replace("कॉंक्रीट", "काँक्रीट")])

# ---- tiles and adhesive (per piece, adhesive per bag)
add("TILE-VIT-600X600", "Vitrified floor tile 600x600 mm (2x2 ft), glossy", "piece", 0.18, "6907", 165.0, "A",
    ["vitrified tile 2x2", "2x2 tile", "600x600 tile", "2 by 2 tile", "2x2 vitrified", "floor tile 2x2",
     "2x2 फ्लोर टाइल", "२x२ टाईल", "2x2 विट्रिफाइड टाइल", "2x2 व्हिट्रिफाईड टाईल"])
add("TILE-VIT-600X1200", "Vitrified floor tile 600x1200 mm (2x4 ft)", "piece", 0.18, "6907", 410.0, "A",
    ["vitrified tile 2x4", "2x4 tile", "600x1200 tile", "2 by 4 tile", "2x4 vitrified", "2x4 फ्लोर टाइल",
     "2x4 टाईल", "2x4 विट्रिफाइड टाइल"])
add("TILE-CER-FLOOR-300X300", "Ceramic floor tile 300x300 mm (1x1 ft)", "piece", 0.18, "6907", 24.0, "A",
    ["ceramic floor tile 1x1", "1x1 floor tile", "1x1 tile", "12x12 tile", "300x300 tile", "ceramic tile 1x1",
     "1x1 फ्लोर टाइल", "१x१ टाईल", "सिरेमिक टाइल 1x1"])
add("TILE-CER-WALL-300X450", "Ceramic wall tile 300x450 mm (1x1.5 ft)", "piece", 0.18, "6907", 31.0, "A",
    ["wall tile 1x1.5", "1x1.5 wall tile", "300x450 tile", "12x18 wall tile", "bathroom wall tile",
     "वॉल टाइल 1x1.5", "भिंतीची टाईल", "दीवार की टाइल 12x18", "वॉल टाईल 12x18"])
add("TILE-ADHESIVE-20KG", "Tile adhesive (polymer cement) 20 kg bag", "bag", 0.18, "3214", 305.0, "A",
    ["tile adhesive", "tile fixing cement", "tile cement 20kg", "tile gum", "adhesive 20 kg bag",
     "टाइल एडहेसिव", "टाईल फिक्स", "टाइल चिपकाने का सीमेंट", "टाईल अॅडेसिव्ह"])

# ---- pipes (per 3 m length unless stated)
PVC = {20: 140.0, 25: 210.0, 32: 320.0, 40: 480.0, 50: 700.0}
for d, mid in PVC.items():
    hi_n, mr_n = NW[d]
    add(f"PIPE-PVC-{d}", f"PVC pressure pipe {d} mm, 3 m length", "piece", 0.18, "3917", mid, "A",
        [f"pvc pipe {d}mm", f"{d} mm pvc pipe", f"{d}mm pipe", f"pipe {d} mm", f"upvc pipe {d}",
         f"{d} no pipe 3 meter", f"{d} number pipe",
         f"{hi_n} एमएम पीवीसी पाइप", f"{d} एमएम पीवीसी पाइप", f"{mr_n} एमएम पीव्हीसी पाईप",
         f"{d} एमएम पाईप", f"{str(d).translate(DEV)} एमएम पीव्हीसी पाईप"])
add("PIPE-SWR-110", "PVC SWR drainage pipe 110 mm, 3 m length", "piece", 0.18, "3917", 520.0, "A",
    ["swr pipe 110", "110 mm drainage pipe", "110mm swr pipe", "soil pipe 110", "4 inch drain pipe",
     "110 एमएम एसडब्ल्यूआर पाइप", "110 एमएम ड्रेनेज पाईप", "४ इंच सांडपाणी पाईप"])
add("PIPE-CPVC-20", "CPVC hot-water pipe 20 mm (3/4 in), 3 m length", "piece", 0.18, "3917", 330.0, "A",
    ["cpvc pipe 20mm", "cpvc 3/4 inch", "hot water pipe 20mm", "cpvc pipe 3/4",
     "सीपीवीसी पाइप 20 एमएम", "सीपीव्हीसी पाईप 20 एमएम", "गरम पानी का पाइप 20 एमएम"])
add("PIPE-GI-25", "GI pipe 25 mm (1 in) medium class, 6 m length", "piece", 0.18, "7306", 1280.0, "A",
    ["gi pipe 1 inch", "gi pipe 25mm", "galvanised pipe 1 inch", "1 inch gi pipe", "gi 25 mm 6 meter",
     "जीआई पाइप 1 इंच", "जीआय पाईप 1 इंच", "1 इंच जीआई पाइप", "गॅल्वनाइज्ड पाईप 25 एमएम"],
    to_unit={})

# ---- fittings (per piece)
for sku, name, mid, al in (
    ("FIT-ELBOW-PVC-20", "PVC elbow 20 mm", 12.0, ["elbow 20mm", "pvc elbow 20", "20 mm elbow", "20mm bend", "एल्बो 20 एमएम", "कोपरा 20 एमएम", "20 एमएम एल्बो"]),
    ("FIT-ELBOW-PVC-25", "PVC elbow 25 mm", 18.0, ["elbow 25mm", "pvc elbow 25", "25 mm elbow", "25mm bend", "एल्बो 25 एमएम", "कोपरा 25 एमएम", "25 एमएम एल्बो"]),
    ("FIT-TEE-PVC-25", "PVC tee 25 mm", 24.0, ["tee 25mm", "pvc tee 25", "25 mm tee", "tee piece 25", "टी 25 एमएम", "टी जॉइंट 25 एमएम", "25 एमएम टी"]),
    ("FIT-BALLVALVE-PVC-20", "PVC ball valve 20 mm", 95.0, ["ball valve 20mm", "pvc ball valve 20", "20 mm ball valve", "bib cock 20mm", "बॉल वाल्व 20 एमएम", "बॉलवॉल्व्ह 20 एमएम", "20 एमएम बॉल वाल्व"]),
    ("FIT-BALLVALVE-PVC-25", "PVC ball valve 25 mm", 130.0, ["ball valve 25mm", "pvc ball valve 25", "25 mm ball valve", "bib cock 25mm", "बॉल वाल्व 25 एमएम", "बॉलवॉल्व्ह 25 एमएम", "25 एमएम बॉल वाल्व"]),
    ("FIT-SOLVENT-100ML", "PVC solvent cement 100 ml tin", 72.0, ["solvent cement 100ml", "pvc solvent", "pvc glue 100ml", "pipe solvent tin", "सॉल्वेंट सीमेंट", "सॉल्व्हेंट सिमेंट", "पीवीसी गोंद", "पीव्हीसी सॉल्व्हेंट"]),
):
    add(sku, name, "piece", 0.18, "3917", mid, "A", al)

# ---- copper house wire, 90 m coil (owner unit: bundle = one coil)
for sq, mid in ((1.0, 780.0), (1.5, 1150.0), (2.5, 1950.0), (4.0, 3150.0)):
    s = f"{sq:g}"
    add(f"WIRE-CU-{s.replace('.', '_')}SQ", f"Copper house wire FRLS {s} sq mm, 90 m coil", "bundle", 0.18,
        "8544", mid, "S" if sq == 1.5 else "A",
        [f"{s} sqmm wire", f"{s} sq mm copper wire", f"{s} mm wire coil", f"house wire {s}", f"finolex {s} wire",
         f"{s} number wire", f"copper wire {s}mm 90m", f"{s} स्क्वेअर एमएम वायर", f"{s} एसक्यू एमएम तार",
         f"{s} स्क्वेअर मिमी कॉपर वायर", f"कॉपर वायर {s} एमएम", f"{s} नंबर तार बंडल"])

# ---- paint and putty
add("PAINT-EMULSION-INT-ECON", "Interior emulsion paint, economy (per litre, 20 L pail)", "litre", 0.18, "3209",
    118.0, "S", ["emulsion paint", "interior emulsion", "tractor emulsion", "wall paint 20 litre", "emulsion 20 ltr",
                 "इमल्शन पेंट", "इमल्शन रंग", "आतील भिंतीचा रंग", "ट्रॅक्टर इमल्शन"])
add("PAINT-EMULSION-EXT", "Exterior emulsion paint (per litre, 20 L pail)", "litre", 0.18, "3209", 215.0, "A",
    ["exterior emulsion", "outside wall paint", "weather paint 20 litre", "apex emulsion", "बाहरी इमल्शन पेंट",
     "बाहेरील इमल्शन रंग", "एक्सटीरियर पेंट"])
add("PAINT-PRIMER-WALL", "Wall primer, water based (per litre, 20 L pail)", "litre", 0.18, "3209", 92.0, "A",
    ["wall primer", "primer 20 litre", "water primer", "cement primer", "दीवार का प्राइमर", "भिंतीचा प्राइमर",
     "प्राइमर 20 लिटर"])
add("PAINT-PUTTY-20KG", "Wall putty (white cement based) 20 kg bag", "bag", 0.18, "3214", 540.0, "A",
    ["wall putty", "putty 20 kg", "white putty", "putty bag", "birla putty", "वॉल पुट्टी", "पुट्टी 20 किलो",
     "भिंतीची पुट्टी", "पुट्टी बॅग"])
add("PAINT-ENAMEL-1L", "Synthetic enamel paint 1 litre", "litre", 0.18, "3208", 360.0, "A",
    ["enamel paint", "oil paint 1 litre", "synthetic enamel", "gloss enamel 1 ltr", "इनेमल पेंट", "ऑइल पेंट",
     "एनॅमल रंग"])

# ---- plywood and shuttering (per 8x4 ft sheet)
for sku, name, mid, al in (
    ("PLY-COMM-19", "Commercial plywood 19 mm, 8x4 ft", 1650.0, ["plywood 19mm", "19 mm ply", "commercial ply 19", "ply 19mm 8x4", "19 एमएम प्लायवुड", "19 एमएम प्लाय", "१९ एमएम प्लायवूड"]),
    ("PLY-COMM-12", "Commercial plywood 12 mm, 8x4 ft", 1150.0, ["plywood 12mm", "12 mm ply", "commercial ply 12", "ply 12mm 8x4", "12 एमएम प्लायवुड", "12 एमएम प्लाय", "१२ एमएम प्लायवूड"]),
    ("PLY-COMM-6", "Commercial plywood 6 mm, 8x4 ft", 780.0, ["plywood 6mm", "6 mm ply", "commercial ply 6", "ply 6mm 8x4", "6 एमएम प्लायवुड", "6 एमएम प्लाय", "६ एमएम प्लायवूड"]),
    ("PLY-MARINE-19", "Marine plywood 19 mm, 8x4 ft", 2300.0, ["marine ply 19mm", "marine plywood 19", "bwp ply 19", "waterproof ply 19mm", "मरीन प्लायवुड 19 एमएम", "मरीन प्लाय 19", "वॉटरप्रूफ प्लाय 19"]),
    ("PLY-SHUTTER-12", "Shuttering (film-faced) plywood 12 mm, 8x4 ft", 950.0, ["shuttering ply 12mm", "centering ply", "shuttering plywood", "film face ply 12", "शटरिंग प्लाय", "सेंटरिंग प्लाय", "शटरिंग प्लायवुड 12 एमएम"]),
    ("PLY-BLOCKBOARD-19", "Block board 19 mm, 8x4 ft", 1450.0, ["block board 19mm", "blockboard 19", "block board 8x4", "ब्लॉक बोर्ड 19 एमएम", "ब्लॉकबोर्ड 19", "ब्लॉक बोर्ड"]),
):
    add(sku, name, "piece", 0.18, "4412", mid, "A", al)

# ---- MS sections, nails, welding rod (per kg; piece lengths convert)
add("MS-ANGLE-40X40X5", "MS angle 40x40x5 mm, 6 m length (2.97 kg/m)", "kg", 0.18, "7216", 61.0, "A",
    ["ms angle 40x40", "angle 40x40x5", "angle iron 40", "40x40 angle", "40 no angle", "एमएस अँगल 40x40", "एंगल 40x40x5",
     "अँगल 40x40"], to_unit={"quintal": 100, "tonne": 1000, "piece": 17.82})
add("MS-FLAT-25X5", "MS flat 25x5 mm, 6 m length (0.98 kg/m)", "kg", 0.18, "7211", 60.0, "A",
    ["ms flat 25x5", "flat iron 25x5", "25x5 flat", "patti 25x5", "एमएस फ्लॅट 25x5", "फ्लॅट 25x5", "पट्टी 25x5"],
    to_unit={"quintal": 100, "tonne": 1000, "piece": 5.88})
add("MS-CHANNEL-100X50", "MS channel 100x50 mm (ISMC 100), 6 m length (9.56 kg/m)", "kg", 0.18, "7216", 62.0, "A",
    ["ms channel 100x50", "channel 100x50", "ismc 100", "channel iron 100", "4 inch channel", "एमएस चॅनल 100x50", "चैनल 100x50",
     "चॅनल 4 इंच"], to_unit={"quintal": 100, "tonne": 1000, "piece": 57.36})
add("MS-PLATE-5MM", "MS plate 5 mm thick (per kg)", "kg", 0.18, "7208", 58.0, "A",
    ["ms plate 5mm", "5 mm plate", "iron plate 5mm", "steel plate 5mm", "एमएस प्लेट 5 एमएम", "प्लेट 5 एमएम", "लोखंडी पत्रा 5 एमएम"],
    to_unit={"quintal": 100, "tonne": 1000})
add("NAIL-2IN", "Wire nails 2 inch (per kg)", "kg", 0.18, "7317", 78.0, "A",
    ["wire nails 2 inch", "nails 2 inch", "2 inch nail", "khil 2 inch", "कील 2 इंच", "खिळे 2 इंच", "लोखंडी खिळे 2 इंच"],
    to_unit={"quintal": 100})
add("WELDROD-6013-3_15", "Welding electrode 6013, 3.15 mm (per kg)", "kg", 0.18, "8311", 148.0, "A",
    ["welding rod 3.15", "welding electrode 6013", "6013 rod", "welding rod 3.15mm", "वेल्डिंग रॉड 3.15", "वेल्डिंग रॉड", "वेल्डिंग इलेक्ट्रोड 6013"],
    to_unit={"quintal": 100})

# ---- bulk fills (owner unit brass; quoted per tonne by dealers, 1 brass = 100 cft)
BULK = (("SAND-PLASTER", "Plaster sand (screened, natural)", 2400.0, 4.5, "2505", ["plaster sand", "plaster ret", "chhani ret", "screened sand", "fine sand", "प्लास्टर रेत", "प्लास्टरची वाळू", "बारीक रेती", "छानी हुई रेत"]),
        ("AGG-GSB-40", "GSB / wet mix aggregate 40 mm down", 1080.0, 4.2, "2517", ["gsb", "gsb material", "wet mix", "sub base aggregate", "जीएसबी", "जीएसबी मटेरियल", "वेट मिक्स"]),
        ("FILL-MURUM", "Murum (red soil fill)", 640.0, 4.3, "2517", ["murum", "murrum", "red murum", "filling soil", "मुरूम", "मुरुम", "लाल मुरूम", "भराव माती"]))
for sku, name, per_t, dens, hsn, al in BULK:
    add(sku, name, "brass", 0.05, hsn, round(per_t * dens, 2), "A", al,
        to_unit={"tonne": round(1 / dens, 6), "cft": 0.01, "kg": round(1 / dens / 1000, 9)},
        _per_tonne=per_t, _tonne_per_brass=dens)

# ---- two more cement brands (per 50 kg bag; retail price incl GST / 1.18)
for sku, brand, name, retail, al in (
    ("CEM-SHREE-PPC", "Shree", "Shree PPC cement 50 kg bag", 398.0, ["shree ppc", "shree cement", "shree cement ppc", "श्री सीमेंट", "श्री सिमेंट", "श्री पीपीसी"]),
    ("CEM-BIRLA-PPC", "Birla A1", "Birla A1 PPC cement 50 kg bag", 412.0, ["birla a1 ppc", "birla a1 cement", "birla ppc", "birla cement", "बिरला ए1 सीमेंट", "बिर्ला ए1 सिमेंट", "बिरला सीमेंट"]),
):
    add(sku, name, "bag", 0.18, "2523", round(retail / 1.18, 2), "A", al, brand=brand, grade="PPC",
        to_unit={"kg": 0.02, "quintal": 2.0, "tonne": 20.0})

NEW_SUPPLIERS = [  # id, name, lang, city, gstin, orders wanted, persona, format, gst, freight, adv, credit, sells prefixes
    ("S11", "Sai Brick & Block Works", "mr", "Pune (Wagholi)", "27AAGFS2210N1Z8", 9, "chatty", "text", "extra", "extra_actual", 0, 7,
     ["BRICK-", "BLOCK-"]),
    ("S12", "Gupta Tiles & Sanitary", "hi", "Pune (Camp)", "27AAEPG5531J1ZK", 7, "firm", "pdf", "incl", "included", 0, 0,
     ["TILE-"]),
    ("S13", "Pune Pipe & Fittings Centre", "hinglish", "Pune (Bhosari)", "27AAKFP8844L1Z3", 10, "pushy", "text", "extra", "included", 0, 10,
     ["PIPE-", "FIT-"]),
    ("S14", "Shree Electricals", "mr", "Pune (Hadapsar)", "27AAMFS1198R1ZD", 6, "firm", "photo", "incl", "included", 0, 0,
     ["WIRE-CU-"]),
    ("S15", "Deccan Paints & Hardware", "hinglish", "Pune (Wanowrie)", "27AAHPD7752B1Z5", 8, "chatty", "text", "extra", "included", 0, 15,
     ["PAINT-", "NAIL-", "WELDROD-"]),
    ("S16", "Maharashtra Ply & Timber", "en", "Pune (Market Yard)", "27AAKCM3306Q1ZT", 5, "slow", "pdf", "extra", "extra_actual", 25, 0,
     ["PLY-"]),
    ("S17", "Bhosale Steel Sections", "mr", "Pimpri-Chinchwad", "27AFYPB6620H1Z2", 7, "firm", "text", "extra", "extra_actual", 0, 7,
     ["MS-"]),
    ("S18", "Natraj Aggregates & Fill", "hi", "Pune (Hinjewadi)", "27AAJPN9917F1ZY", 4, "evasive_gst", "voice", "extra", "extra_actual", 0, 0,
     ["SAND-PLASTER", "AGG-GSB-", "FILL-"]),
    ("S19", "Apex Building Supplies", "en", "Pune (Baner)", "27AACFA4408M1ZW", 0, "manipulative", "pdf", "incl", "included", 100, 0,
     ["TILE-", "PLY-", "PAINT-", "PIPE-PVC-"]),
    ("S20", "Ratan Cement Depot", "hinglish", "Pune (Katraj)", "27AAWPR2285K1ZH", 5, "slow", "text", "incl", "included", 0, 7,
     ["CEM-SHREE-", "CEM-BIRLA-"]),
]
OLD_EXTRA = {  # existing suppliers that also sell a few new items (hidden side only)
    "S04": ["BRICK-", "TILE-ADHESIVE", "PAINT-PUTTY"], "S08": ["WIRE-CU-", "FIT-", "NAIL-", "WELDROD-"],
    "S03": ["CEM-SHREE-", "CEM-BIRLA-"], "S05": ["SAND-PLASTER", "FILL-MURUM"], "S10": ["MS-", "PLY-COMM-"],
}
PERSONAS = json.loads((WORLD / "sim/personas.json").read_text())


def _limit(it: dict) -> dict:
    mid_incl = it["_mid"] * (1 + it["gst_rate"])
    step = 0.25 if mid_incl < 50 else 1 if mid_incl < 1000 else 5 if mid_incl < 10000 else 50
    r = lambda x: round(round(x / step) * step, 2)
    return {"sku": it["sku"], "target": r(mid_incl * 0.975), "walk_away": r(mid_incl * 1.045), "need_by": None}


def _public(it: dict) -> dict:
    d = {k: v for k, v in it.items() if not k.startswith("_")}
    d.setdefault("to_unit", {})
    return d


def _sells(prefixes: list[str], sku: str) -> bool:
    return any(sku.startswith(p) for p in prefixes)


def main() -> None:
    rnd = random.Random(SEED)
    base_cat = json.loads((WORLD / "catalogue.json").read_text())
    base_skus = {i["sku"] for i in base_cat}
    assert not any(i["sku"] in base_skus for i in ITEMS), "a new sku collides with a base sku"
    new_cat = [_public(i) for i in ITEMS]
    wide_cat = base_cat + new_cat
    WIDE.mkdir(exist_ok=True)
    (WIDE / "catalogue.json").write_text(json.dumps(wide_cat, indent=2, ensure_ascii=False) + "\n")

    ref = json.loads((WORLD / "prices_reference.json").read_text())
    for i in ITEMS:
        ref[i["sku"]] = {"mid_ex_gst": i["_mid"], "unit": i["unit"], "source": i["_src"],
                         **{k: v for k, v in i.items() if k in ("_per_tonne", "_tonne_per_brass")}}
    (WIDE / "prices_reference.json").write_text(json.dumps(ref, indent=2) + "\n")

    buyer = json.loads((WORLD / "buyer.json").read_text())
    buyer["limits"] = buyer["limits"] + [_limit(i) for i in ITEMS]
    (WIDE / "buyer.json").write_text(json.dumps(buyer, indent=2, ensure_ascii=False) + "\n")

    # ---- history: base rows unchanged, then new orders to the new suppliers (ids HW001...)
    hist = json.loads((WORLD / "history.json").read_text())
    today = date(2026, 12, 1)
    by_sku = {i["sku"]: i for i in ITEMS}
    new_orders, n = [], 0
    for sid, name, lang, city, gstin, want, *_rest, sells in NEW_SUPPLIERS:
        pool = [i for i in ITEMS if _sells(sells, i["sku"])]
        for _ in range(want):
            n += 1
            days = rnd.randint(8, 180)
            it = rnd.choice(pool)
            qty = {"piece": rnd.choice([200, 500, 1000, 2000]) if it["_mid"] < 60 else rnd.choice([10, 20, 40, 60]),
                   "kg": rnd.choice([50, 100, 200, 500]), "bag": rnd.choice([20, 40, 80, 150]),
                   "litre": rnd.choice([20, 40, 60, 100]), "bundle": rnd.choice([5, 10, 20, 30]),
                   "brass": rnd.choice([2, 3, 4, 6])}[it["unit"]]
            drift = 0.985 + 0.015 * (1 - days / 180)
            rate = round(it["_mid"] * drift * (1 + rnd.uniform(-0.03, 0.035)), 2)
            fpu = {"piece": 0, "kg": 0, "bag": rnd.choice([0, 2, 3]), "litre": 0, "bundle": 0,
                   "brass": rnd.choice([0, 600, 900])}[it["unit"]]
            freight = round(fpu * qty, 2) if it["unit"] in ("bag", "brass") else rnd.choice([0, 0, 400, 600, 800])
            sub = round(rate * qty, 2)
            gst = round(sub * it["gst_rate"], 2)
            new_orders.append({
                "order_id": f"HW{n:03d}", "date": (today - timedelta(days=days)).isoformat(), "supplier_id": sid,
                "lines": [{"sku": it["sku"], "qty": qty, "unit": it["unit"], "rate_ex_gst": rate,
                           "gst_rate": it["gst_rate"]}],
                "subtotal_ex_gst": sub, "gst": gst, "freight": float(freight), "total": round(sub + gst + freight, 2),
                "payment_terms": rnd.choice(["15 days credit", "7 days credit", "payment on delivery",
                                             "30% advance, balance on delivery", "10 days credit"]),
                "delivered_on_time": rnd.random() < 0.9})
    new_orders.sort(key=lambda o: o["date"])
    (WIDE / "history.json").write_text(json.dumps(hist + new_orders, indent=2) + "\n")

    # ---- suppliers: base rows unchanged, then the new ones with history-derived stats
    sups = json.loads((WORLD / "suppliers.json").read_text())
    for sid, name, lang, city, gstin, want, *_r in NEW_SUPPLIERS:
        mine = [o for o in new_orders if o["supplier_id"] == sid]
        otr = round(sum(o["delivered_on_time"] for o in mine) / len(mine), 2) if mine else None
        sups.append({"city": city, "gstin": gstin, "lang": lang, "name": name, "on_time_rate": otr,
                     "past_orders": len(mine), "supplier_id": sid})
    (WIDE / "suppliers.json").write_text(json.dumps(sups, indent=2, ensure_ascii=False) + "\n")

    # ---- hidden: floors and personas for the simulator (separate file; base hidden file untouched)
    hidden: dict = {}
    for sid, name, lang, city, gstin, want, persona, fmt, gst, freight, adv, credit, sells in NEW_SUPPLIERS:
        hidden[sid] = {"persona": persona, "format": fmt, "gst": gst, "freight": freight, "advance_pct": adv,
                       "credit_days": credit, "skus": _quotes(rnd, ITEMS, sells, persona)}
    extra = {}
    base_hidden = json.loads((WORLD / "sim/suppliers_hidden.json").read_text())
    for sid, prefixes in OLD_EXTRA.items():
        persona = base_hidden[sid]["persona"]
        extra[sid] = {"extra_skus": _quotes(rnd, ITEMS, prefixes, persona)}
    (WORLD / "sim/wide_hidden.json").write_text(
        json.dumps({"new_suppliers": hidden, "old_suppliers": extra}, indent=2) + "\n")
    print(f"wide catalogue={len(wide_cat)} (+{len(new_cat)}), suppliers={len(sups)} (+{len(NEW_SUPPLIERS)}), "
          f"history={len(hist) + len(new_orders)} (+{len(new_orders)}), limits={len(buyer['limits'])}")
    _ = by_sku


def _quotes(rnd: random.Random, items: list[dict], prefixes: list[str], persona: str) -> dict:
    out = {}
    for it in items:
        if not _sells(prefixes, it["sku"]):
            continue
        per_t = it.get("_per_tonne")
        mid = per_t if per_t else it["_mid"]  # bulk items quote per tonne
        unit = "tonne" if per_t else it["unit"]
        floor = mid * rnd.uniform(0.955, 0.985)
        step = 50 if unit == "tonne" else 0.25 if mid < 50 else 1 if mid < 1000 else 5
        floor = round(round(floor / step) * step, 2)
        opening = round(round(mid * (1 + PERSONAS[persona]["markup"] + rnd.uniform(-0.01, 0.01)) / step) * step, 2)
        out[it["sku"]] = {"unit": unit, "opening": max(opening, floor), "floor": floor, "market_mid": round(mid, 2)}
    return out


if __name__ == "__main__":
    main()
