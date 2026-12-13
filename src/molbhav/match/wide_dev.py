"""Dev set for near-sibling matching on world/wide/catalogue.json (written from templates, 4 languages; size, grade and
dimension written in several ways). Each row: text, lang, sku (the one right item) or family (a set of siblings when the
mention leaves an attribute out: the right answer is to ask, naming `missing`). Dev only; hold-out sets are never read.
"""

from __future__ import annotations

HI = {"20": "बीस", "25": "पच्चीस", "32": "बत्तीस", "40": "चालीस", "50": "पचास", "12": "बारह", "19": "उन्नीस", "6": "छह", "10": "दस"}
MR = {"20": "वीस", "25": "पंचवीस", "32": "बत्तीस", "40": "चाळीस", "50": "पन्नास", "12": "बारा", "19": "एकोणीस", "6": "सहा", "10": "दहा"}


def rows() -> list[dict]:
    out: list[dict] = []

    def add(lang: str, sku: str, *texts: str) -> None:
        out.extend({"text": t, "lang": lang, "sku": sku} for t in texts)

    def ask(lang: str, text: str, family: list[str], missing: str) -> None:
        out.append({"text": text, "lang": lang, "family": family, "missing": missing})

    for n in (20, 25, 32, 40, 50):
        s = f"PIPE-PVC-{n}"
        add("en", s, f"{n} mm pvc pipe", f"pvc pressure pipe {n}mm 3 m", f"upvc pipe {n} mm")
        add("hinglish", s, f"{n} mm pvc pipe kitne ka", f"pipe {n}mm pvc chahiye")
        add("hi", s, f"{n} एमएम पीवीसी पाइप", *([f"{HI[str(n)]} एमएम पीवीसी पाइप"] if str(n) in HI else []))
        add("mr", s, f"{n} एमएम पीव्हीसी पाईप", *([f"{MR[str(n)]} एमएम पीव्हीसी पाईप"] if str(n) in MR else []))
    add("en", "PIPE-SWR-110", "110 mm swr pipe", "4 inch drain pipe", "soil pipe 110mm")
    add("hi", "PIPE-SWR-110", "110 एमएम एसडब्ल्यूआर पाइप")
    add("en", "PIPE-CPVC-20", "cpvc pipe 20 mm", "hot water pipe 3/4 inch cpvc")
    add("hi", "PIPE-CPVC-20", "सीपीवीसी पाइप 20 एमएम")
    add("en", "PIPE-GI-25", "gi pipe 1 inch", "1'' galvanised pipe", "gi pipe 25 mm medium")
    add("hinglish", "PIPE-GI-25", "gi pipe 1 inch 6 meter")
    for n in (20, 25):
        add("en", f"FIT-ELBOW-PVC-{n}", f"pvc elbow {n} mm", f"{n}mm bend pvc")
        add("hi", f"FIT-ELBOW-PVC-{n}", f"एल्बो {n} एमएम")
        add("en", f"FIT-BALLVALVE-PVC-{n}", f"pvc ball valve {n}mm", f"{n} mm bib cock")
        add("mr", f"FIT-BALLVALVE-PVC-{n}", f"बॉल वाल्व {n} एमएम")
    add("en", "FIT-TEE-PVC-25", "pvc tee 25 mm", "25mm tee piece")
    add("en", "FIT-SOLVENT-100ML", "pvc solvent cement 100 ml", "pipe solvent tin")
    for v, k in (("1", "1SQ"), ("1.5", "1_5SQ"), ("2.5", "2_5SQ"), ("4", "4SQ")):
        s = f"WIRE-CU-{k}"
        add("en", s, f"{v} sq mm copper house wire", f"{v}sqmm frls wire coil", f"house wire {v} sq mm 90 m")
        add("hinglish", s, f"{v} sqmm wire coil chahiye")
    for g in (18, 21):
        add("en", f"WIRE-BIND-{g}G", f"binding wire {g} gauge", f"{g}g binding wire")
        add("hinglish", f"WIRE-BIND-{g}G", f"bandhan taar {g} number")
        add("hi", f"WIRE-BIND-{g}G", f"बाइंडिंग वायर {g} गेज")
    for t in (6, 12, 19):
        s = f"PLY-COMM-{t}"
        add("en", s, f"{t} mm commercial plywood 8x4", f"commercial ply {t}mm")
        add("hinglish", s, f"{t}mm ply chahiye commercial")
    add("en", "PLY-MARINE-19", "19 mm marine plywood", "bwp ply 19mm", "waterproof plywood 19 mm 8x4")
    add("en", "PLY-SHUTTER-12", "12 mm shuttering plywood", "film faced ply 12mm", "centering ply 12 mm")
    add("hi", "PLY-SHUTTER-12", "शटरिंग प्लाय 12 एमएम")
    add("en", "PLY-BLOCKBOARD-19", "19 mm block board", "blockboard 19mm 8x4")
    add("en", "TILE-VIT-600X600", "2x2 vitrified tile", "600x600 vitrified floor tile", "24x24 vitrified", "2 by 2 glossy vitrified tile")
    add("hinglish", "TILE-VIT-600X600", "2x2 ki vitrified tile")
    add("en", "TILE-VIT-600X1200", "2x4 vitrified tile", "600x1200 mm tile", "24x48 vitrified tile")
    add("en", "TILE-CER-FLOOR-300X300", "1x1 ceramic floor tile", "300x300 floor tile", "12x12 ceramic tile")
    add("en", "TILE-CER-WALL-300X450", "1x1.5 wall tile", "300x450 wall tile", "12x18 ceramic wall tile")
    add("en", "TILE-ADHESIVE-20KG", "tile adhesive 20 kg bag", "tile fixing cement 20kg")
    add("en", "MS-ANGLE-40X40X5", "ms angle 40x40x5", "angle iron 40x40 5 mm", "40x40x5 angle 6 m")
    add("hinglish", "MS-ANGLE-40X40X5", "40 no angle 5 mm")
    add("en", "MS-FLAT-25X5", "ms flat 25x5", "25x5 flat iron 6 m")
    add("hi", "MS-FLAT-25X5", "एमएस फ्लैट 25x5")
    add("en", "MS-CHANNEL-100X50", "ms channel 100x50", "ismc 100 channel", "4 inch channel iron")
    add("en", "MS-PLATE-5MM", "ms plate 5 mm", "5mm iron plate per kg")
    add("en", "NAIL-2IN", "2 inch wire nails", "nails 2 inch per kg")
    add("hi", "NAIL-2IN", "कील 2 इंच")
    add("en", "WELDROD-6013-3_15", "welding rod 6013 3.15 mm", "3.15mm welding electrode")
    for t in (100, 150):
        add("en", f"BLOCK-AAC-{t}", f"aac block {t} mm", f"{t}mm aac block 600x200")
        add("hinglish", f"BLOCK-AAC-{t}", f"siporex {t} mm")
    for n in (4, 6, 8):
        add("en", f"BLOCK-HOLLOW-{n}", f"{n} inch hollow block", f"concrete block {n}'' hollow")
        add("hi", f"BLOCK-HOLLOW-{n}", f"{n} इंच होलो ब्लॉक")
    for n in (10, 20, 40):
        add("en", f"AGG-{n}MM", f"{n} mm crushed stone aggregate", f"{n}mm metal")
        add("hinglish", f"AGG-{n}MM", f"{n} mm gitti")
        add("mr", f"AGG-{n}MM", f"{n} एमएम खडी")
    add("en", "COVER-25", "25 mm cover block", "concrete cover block 25mm")
    add("en", "PAINT-EMULSION-EXT", "exterior emulsion paint 20 litre", "outside wall emulsion 20 ltr")
    add("en", "PAINT-EMULSION-INT-ECON", "interior emulsion economy 20 litre", "tractor emulsion 20 ltr")
    add("en", "PAINT-PRIMER-WALL", "wall primer 20 litre water based")
    add("en", "PAINT-PUTTY-20KG", "wall putty 20 kg bag", "white cement putty 20kg")
    add("en", "PAINT-ENAMEL-1L", "synthetic enamel paint 1 litre")
    for n in (12, 16, 20):
        add("en", f"TMT-{n}-FE550D", f"{n} mm Fe550D TMT bar", f"TMT {n}mm fe 550d")
        add("hinglish", f"TMT-{n}-FE500D", f"{n} mm saria fe500d") if n != 12 else None
    add("en", "TMT-12-FE500", "12 mm Fe500 TMT bar (plain fe500)")
    add("en", "CEM-AMBUJA-OPC53", "Ambuja OPC 53 grade cement bag")
    add("en", "CEM-ULTRATECH-OPC53", "UltraTech OPC53 cement 50 kg")
    add("en", "CEM-ACC-PPC", "ACC PPC cement bag")
    add("hi", "CEM-DALMIA-PPC", "डालमिया पीपीसी सीमेंट")
    # mentions with an attribute missing: the right move is to ask, with the siblings as candidates
    ask("en", "pvc pipe 3 m", [f"PIPE-PVC-{n}" for n in (20, 25, 32, 40, 50)], "size")
    ask("hinglish", "pvc pipe chahiye 5 piece", [f"PIPE-PVC-{n}" for n in (20, 25, 32, 40, 50)], "size")
    ask("hi", "पीवीसी पाइप चाहिए", [f"PIPE-PVC-{n}" for n in (20, 25, 32, 40, 50)], "size")
    ask("en", "commercial plywood 8x4", [f"PLY-COMM-{t}" for t in (6, 12, 19)], "thickness")
    ask("en", "12 mm ply 8x4 ft", ["PLY-COMM-12", "PLY-SHUTTER-12"], "type")
    ask("hi", "12 एमएम प्लायवुड", ["PLY-COMM-12", "PLY-SHUTTER-12"], "type")
    ask("en", "19 mm ply 8x4 ft", ["PLY-COMM-19", "PLY-MARINE-19", "PLY-BLOCKBOARD-19"], "type")
    ask("hi", "19 एमएम प्लायवुड", ["PLY-COMM-19", "PLY-MARINE-19", "PLY-BLOCKBOARD-19"], "type")
    ask("hi", "प्लायवुड 8x4 कमर्शियल", [f"PLY-COMM-{t}" for t in (6, 12, 19)], "thickness")
    ask("en", "pvc elbow", ["FIT-ELBOW-PVC-20", "FIT-ELBOW-PVC-25"], "size")
    ask("hinglish", "ball valve pvc kitne ka", ["FIT-BALLVALVE-PVC-20", "FIT-BALLVALVE-PVC-25"], "size")
    ask("en", "binding wire 10 kg", ["WIRE-BIND-18G", "WIRE-BIND-21G"], "gauge")
    ask("hinglish", "bandhan taar chahiye", ["WIRE-BIND-18G", "WIRE-BIND-21G"], "gauge")
    ask("en", "copper house wire coil 90 m", [f"WIRE-CU-{k}" for k in ("1SQ", "1_5SQ", "2_5SQ", "4SQ")], "sq mm")
    ask("en", "aac block 600x200", ["BLOCK-AAC-100", "BLOCK-AAC-150"], "thickness")
    ask("en", "hollow concrete block", [f"BLOCK-HOLLOW-{n}" for n in (4, 6, 8)], "size")
    ask("hinglish", "vitrified tile chahiye glossy", ["TILE-VIT-600X600", "TILE-VIT-600X1200"], "size")
    ask("en", "crushed stone aggregate", [f"AGG-{n}MM" for n in (10, 20, 40)], "size")
    ask("mr", "खडी पाहिजे", [f"AGG-{n}MM" for n in (10, 20, 40)], "size")
    ask("en", "tmt bar 12 mm", ["TMT-12-FE500D", "TMT-12-FE550D", "TMT-12-FE500"], "grade")
    ask("hi", "12 एमएम सरिया", ["TMT-12-FE500D", "TMT-12-FE550D", "TMT-12-FE500"], "grade")
    ask("en", "tmt 16 mm", ["TMT-16-FE500D", "TMT-16-FE550D"], "grade")
    add("en", "MS-ANGLE-40X40X5", "ms angle iron")
    return out
