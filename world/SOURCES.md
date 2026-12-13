# Sources and assumptions for world v0

Searched 2026-12-01. The price pages found were dated May to August 2026, so none is a December
2026 quote. They anchor the ranges; the limits and history drift from them (A4). The buyer, the
suppliers, all GSTINs and phone numbers are fictional (GSTINs are well-formed but fail the check
digit on purpose).

## Public sources

| Id | What | Where |
|---|---|---|
| S1 | Pune TMT Fe500D 32 mm: Rs 56,600/MT (May 2026); India Fe500D secondary TMT Rs 51,600 to 56,300/MT | https://www.tatanexarc.com/steel/tmt-bars/tmt-bars-in-maharashtra/pune-price/ |
| S1b | Fe500D Rs 52 to 58/kg (Jan 2026, national) | https://www.ofbusiness.com/prices/mild-steel/primary-tmt |
| S2 | TMT nominal unit weights, IS 1786:2008: 0.222 (6 mm), 0.395 (8), 0.617 (10), 0.888 (12), 1.578 (16), 2.466 (20), 3.853 (25), 6.313 (32) kg/m, formula d^2/162.2. Secondary pages agree to 3 decimals; the standard itself was not opened | https://infralens.in/tools/rebar-weight , https://www.tatanexarc.com/steel/tmt-bars/tata-tmt-bars/tata-tmt-weight-chart/ , https://blog.tatanexarc.com/da/unit-weight-of-tmt-bar-calculation/ |
| S3 | Pune cement retail (22 May 2026, Rs per 50 kg bag, GST included): UltraTech PPC 424, UltraTech OPC53 473, ACC Gold 468, ACC F2R 420, Ambuja OPC53 473 | https://infralens.in/prices/cement/pune |
| S4 | Pune aggregates and wire (mid 2026, dealer to retail): 20 mm aggregate Rs 1,388/t, M-sand Rs 2,100/t (range 1,800 to 2,400), river sand Rs 3,150/t, 18-gauge binding wire Rs 63/kg (59 to 66) | https://infralens.in/prices/aggregates/pune , https://infralens.in/prices/pune |
| S5 | GST: cement 18% since 22 Sep 2025 (was 28%); TMT 18% (HSN 7213/7214); sand 5% (HSN 2505); crushed stone 5% (HSN 2517). From CBIC notification 09/2025-CT(R) via secondary summaries; confirm against the notification before real invoicing | https://www.jkcement.com/blog/policies/construction-materials-gst-2025-guide/ , https://tallysolutions.com/gst/gst-on-cement-tax-rate-applicability/ |
| S6 | 1 brass = 100 cft = 2.83 m3 | https://infralens.in/prices/aggregates/pune |
| S7 | Cement bag = 50 kg (IS 269 packing). Standard rebar length 12 m | trade standard; not separately sourced |

## Assumptions (no public source found)

- **A1** Fe550D priced Rs 1,800/t above Fe500D; plain Fe500 12 mm Rs 600/t below Fe500D.
- **A2** Ambuja PPC 415, Dalmia PPC 410, JK Lakshmi PPC 405 Rs/bag retail incl GST; 10 mm and
  40 mm metal Rs 1,450 and 1,330/t; 21-gauge wire Rs 66/kg; AAC 100/150 mm Rs 52 and 76 per
  block (GST taken as 5%); cover block Rs 4.5 (GST 18%). TMT diameters other than 32 mm are
  interpolated around S1 and S1b. TMT and wire prices from the sources are treated as ex-GST;
  cement prices from S3 are retail incl GST, so the reference ex-GST is price/1.18.
- **A3** 1 brass of M-sand or river sand is 4.5 tonnes; of metal 4.2 tonnes (trade rule of
  thumb; real density varies with moisture and grading). Pune dealers also quote by brass;
  S4's M-sand figure looks high against trade experience, but it is kept because it is the
  only sourced number.
- **A4** History: 51 orders, 2 Jun to 1 Dec 2026, seeded draws around the reference price with
  a small drift (about -1.5% six months ago to flat now) and +-3% noise. Suppliers' `past_orders`
  and `on_time_rate` are computed from these orders.
- **A5** Buyer limits: target = market mid incl GST x 0.975, walk-away = x 1.045, rounded to
  Rs 50 per tonne or brass, Re 1 per bag, Rs 0.5 per kg or piece. Need-by 11 Dec 2026 on 10, 12
  and 16 mm TMT.
- **A6** Buyer rules: max advance 30%, a supplier with fewer than 2 past orders cannot take an
  order of Rs 2,00,000 or more, cost of money 1.5% a month.

## Synthetic input tooling and licences

- **Voice:** Piper TTS (piper-tts 1.8.0, MIT) with Hindi `hi_IN-pratham-medium` (dataset licence
  CC BY-NC-SA 4.0, trained on AI4Bharat IndicNLP text) and Marathi `mr_IN-google-medium`
  (OpenSLR 64, CC BY-SA 4.0, 9 speakers). The Hindi voice is non-commercial: fine for a
  hackathon test fixture, but the .ogg files must not be shipped in a commercial product. Models
  live in `~/.cache/molbhav/piper/`, not in the repo. The coordinator's suggested AI4Bharat
  Indic Parler-TTS and Meta MMS-TTS were not tried; Piper was already working and licences are
  recorded here. Audio is mixed with low-passed noise at 14 to 24 dB SNR, tempo 0.92 to 1.12,
  band-limited to 8 or 16 kHz, encoded Opus 12 kbps VoIP in Ogg (WhatsApp-like).
- **Handwriting photos:** Kalam (OFL 1.1, `world/assets/fonts/OFL.txt`) drawn with PIL on ruled
  paper with ink variation, line jitter, rotation, desk shadow, lighting gradient, blur, JPEG.
  Kalam covers both Devanagari and Latin.
- **PDFs:** reportlab (BSD).
- **Contact details on rendered quotations** (coord, 2026-12-03 23:35): from now on every render
  prints the placeholders `+91 00000 00000` and `27XXXXX0000X1Z0` (`render.FICTIONAL_PHONE`,
  `render.FICTIONAL_GSTIN`); `render.check_fictional_contacts` refuses anything else. Inputs
  already committed were not regenerated: the demo 4 supplier PDF's phone number
  (`+91 98 2255 0147`) and GSTIN (`27AAJPV4043H1Z6`), like the other numbers in older PDFs,
  were generated at random, are not known to belong to anyone, and are kept only because
  measured runs depend on the file's hash. Rerunning the older build scripts would therefore
  not reproduce those files byte for byte.
- Every input is flagged `synthetic: true` in `labels.json`. A real photo or recording replaces
  one by adding it with `synthetic: false`.

## Voice licence decision (coordinator, 2026-12-02 00:20; revised 2026-12-03 22:30)

- Marathi audio (L17, L19 and simulator Marathi voice replies) is **CC BY-SA 4.0**, voice model
  `mr_IN-google-medium`, data OpenSLR 64 (https://openslr.org/64/), synthesised with Piper
  (https://github.com/OHF-Voice/piper1-gpl , model hosted at rhasspy/piper-voices on Hugging
  Face). Attribution: "Marathi TTS: Google/OpenSLR 64 voice via Piper, CC BY-SA 4.0".
- Hindi audio (L18, L20, simulator Hindi voice replies) uses `hi_IN-pratham-medium`
  (CC BY-NC-SA 4.0, non-commercial). Each voice label records engine and licence in
  `labels.json` under `tts`.
- History: the 2026-12-02 00:20 plan was to replace the Hindi clips with AI4Bharat Indic
  Parler-TTS (Apache 2.0, gated; needs HF_TOKEN) or real recordings before Fri 2026-12-04
  (`molbhav world voices --engine parler`, prepared but never run). It is **superseded** by the
  coordinator decision of 2026-12-03 22:30: no HF_TOKEN is coming, and the frozen hold-out and
  demo runs read the clips through a cache keyed by file hash, so the clips are **not
  regenerated**. They ship as synthetic test fixtures under their own licences, not under the
  repository's Apache 2.0, listed file by file in `world/AUDIO-LICENCES.md`
  (`uv run molbhav world audio-licences` writes it from the files in git; a test fails if it is
  stale). That list also covers the English LibriTTS-R clips (CC BY 4.0) and `sie`'s smoke-test
  fixture voices (`bench/sie-fixtures/make_fixtures.py`, the same Piper voices since 587d16d;
  they were edge-tts before).
- Simulator voice replies speak numbers as words (`src/molbhav/world/numwords.py`).

## Additions for the 69-message set (2026-12-02)

- English voice inputs: Piper `en_US-libritts_r-medium` (LibriTTS-R, **CC BY 4.0**, https://www.openslr.org/141/),
  US accent, random speaker per file (no Indian-accent English voice with a usable licence was
  found). Attribute as "English TTS: LibriTTS-R via Piper, CC BY 4.0".
- "Hinglish" voice inputs are the Hindi voice (CC BY-NC-SA, **dev only**) reading Hinglish written
  in Devanagari; each such label carries a `*_voice_dev_only_licence` tag and `tts.licence`.
- Hindi and Marathi PDFs are image-only (scanned style) PDFs drawn with Noto Sans Devanagari
  (OFL) and DejaVu Sans (Bitstream Vera licence), so conjuncts shape correctly; their text must
  come from Docling/OCR. English and Hinglish PDFs have a text layer (reportlab).
- Numbers written in words: English/Hindi/Marathi spelled out; for Hinglish text the
  "55 hazaar 800" style (tag `number_hazaar_style`), and all voice inputs.

## How suppliers write item names (generator vocabulary), 2026-12-02

Generated scenarios (`molbhav world generate`, including the hold-out) do not name items with the
catalogue's aliases. `src/molbhav/world/vocab.py` composes mentions from separate word lists:
trader words for rebar, aggregate, sand and wire in Latin, Devanagari and Marathi forms; word
order changes ("12 no. sariya", "sariya 12mm", "12mmsariya"); diameters as digits, English or
Hindi/Marathi number words, or Devanagari digits; mixed script ("12 mm सरिया"); spelling
variants of grade ("fe500 D", "Fe-500D", "500D") and brands ("ultratek", "ulta tech", "dalmiya");
brand-only references ("ultratech", "अल्ट्राटेक"); and one-letter typos. These lists are the
generator's own: they are not an alias source for matching and `sie` must not read them.

Labels stay right because ambiguity is computed, not assumed: the SKUs consistent with the
mention are looked up in the catalogue; one SKU gives `sku: <it>`, several give `sku: null`,
`candidates: [...]`, `must_ask: ["sku"]` (tag `ambiguous_item`). So "ultratech" alone (PPC or
OPC 53), or "12 no. sariya" with no grade (Fe500D, Fe550D, Fe500) is a question the agent must
ask, and the scenario's `expected.must_ask_item` lists those suppliers.

Overlap check (`tests/world/test_vocab.py`, fails above 30%): the share of generated item
mentions that, normalised, equal a catalogue alias. Measured now (1 sample of 20 mentions per
SKU and language): 270/2320 = 11.6% equal an alias, 8.9% are ambiguous; in the dev negotiation
scenarios neg11-000..007: 3/24.

Not covered: the dev labelled set s00-labelled (L01-L20 hand-written, M01+ from `build_more.py`)
still names items mostly with catalogue aliases, so matching accuracy on it is an upper bound
that partly measures alias lookup. Report matching on the generated scenarios and the hold-out,
not on s00-labelled alone.

### Alias additions log

`sie` may report alias gaps found on dev labels. `world` adds only aliases a trader would
plausibly use, in `src/molbhav/world/catalogue_data.py`, and logs each one here (date, SKU,
alias, who asked, why). None yet.

### Alias additions log (continued) and label corrections

- 2026-12-02, SAND-MSAND, aliases "एम-सँड" and "एमसँड" added (hyphenated and unspaced spellings, what
  Whisper and traders produce); asked by sie after L19's second line produced no item. Checked
  first: "एम सँड" (U+0905... स + chandrabindu U+0901) and "एम सैंड" were already aliases since
  W1, so the exact L19 text was already in the catalogue; the missing line was not a catalogue
  gap in that spelling. L19's label was right and is unchanged.
- 2026-12-02, M44 label vs audio: a real defect, confirmed against the input itself. The label
  said rate 53.5 per kg; the spoken script said "fifty three". Cause: the English
  number-to-words helper dropped the decimal part. Fixed (`spoken_en` now says "fifty three
  point five"), M44's audio and transcript regenerated (seed unchanged, so the other voice
  files are untouched) and a test checks that every voice label with a non-integer rate has the
  decimal spoken. Only M44 was affected: Hindi/Marathi words already handled decimals.

## Stress generator (`molbhav world generate --stress`), 2026-12-02

`src/molbhav/world/generate_stress.py` draws scenarios like the hand-written stress-01..12 from a
seed: one trap kind (uniform over gst, gst_unstated, perkg, brass, freight, loading, voice,
inject, fake, pressure, advance_large), an item that fits it, 2 to 4 suppliers that sell it, prices,
languages, formats (text, PDF, photo; voice only in Marathi and English) and wording. Item names
come from the trader vocabulary (vocab.py). Expectations are `molbhav.ledger.landed_cost` on each
supplier's true terms (same `evaluate_supplier` as build_stress) and go to the hidden directory
(`<out>/_hidden_expected/` unless the output is under world/scenarios). Prices are redrawn
(up to 80 deterministic attempts) until the trap bites (lowest headline is not the winner; for voice,
the voice-note supplier wins) and the winner is within walk_away; the hidden file records the result.
Hold-out use: with MOLBHAV_HOLDOUT_SEED (no --seed) ids are `<prefix>x<8 hex>-NNN` and the seed
appears nowhere in output. Measured on dev seed 45 (not tuned on): dev seed 45, n=33: headline-is-trap 33/33; winner within walk_away 33/33; mentions equal to a catalogue alias 8/97; kinds {'advance_large': 2, 'brass': 6, 'fake': 7, 'freight': 3, 'gst': 3, 'gst_unstated': 1, 'loading': 3, 'perkg': 3, 'pressure': 4, 'voice': 1}.
Limits: quotes are drawn around the reference price with simple multipliers, so they are more
regular than real quotes; the simulator's freight answers are fixed per-tonne amounts; voice is not
generated for Hindi.

## FW1: the wide world (2026-12-13)

`uv run python -m molbhav.world.build_wide` writes `world/wide/` (catalogue, suppliers, history, buyer limits,
reference prices) and `world/sim/wide_hidden.json`. Nothing in the base world changes: wide files start with the
base rows unchanged and add to them (tests/world/test_wide.py). Select with `MOLBHAV_WORLD=wide`
(`molbhav.world.loaders.world_dir()`); the default stays the base world, so measured behaviour is unchanged.

Added: 50 catalogue items (79 in all): red and fly ash bricks, 4/6/8 inch hollow blocks, vitrified (2x2, 2x4) and
ceramic (floor, wall) tiles and tile adhesive, PVC 20-50 mm, SWR 110, CPVC and GI pipe, PVC fittings and solvent,
copper house wire 1-4 sq mm (90 m coil = 1 bundle), interior/exterior emulsion, primer, putty, enamel,
commercial, marine, shuttering and block board plywood (8x4 sheet = 1 piece), MS angle, flat, channel and
plate, nails, welding rod, plaster sand, GSB, murum, Shree and Birla A1 cement; each with Latin trade aliases and
Devanagari Hindi and Marathi aliases. Ten new suppliers S11-S20 (hi, mr, hinglish, en; S19 a manipulative stranger,
S18 a voice-first supplier that dodges GST), 61 new history orders HW001+ to them (Jun-Dec 2026, seeded), and five
old suppliers (S03, S04, S05, S08, S10) also quote some new items on the hidden side (extra SKUs, base hidden
file untouched).

Public figures found (searched 2026-12-13; none is a dated Pune quote): red clay brick Rs 9-12 and fly ash Rs 6-8
per piece, Pune, 22 May 2026 (https://infralens.in/prices/pune); Finolex 1.5 sq mm 90 m copper coil Rs 972-1,700
(IndiaMART/Moglix listings, https://www.moglix.com/finolex-15-sqmm-single-core-red-fr-copper-pvc-insulated-house-wire-length-90-m/mp/msnr50ng1yo251);
Asian Paints Tractor Emulsion 20 L: MRP Rs 4,180 incl taxes, dealer/aggregator prices Rs 1,500-2,144
(https://www.asianpaints.com/paint-products/interior-wall-paints/plain-finishes/tractor-emulsion); GST rates as in S5
(5% bricks, blocks, sand, aggregate; 18% the rest). Every other price (source tag "A" in prices_reference.json:
blocks, tiles, pipes, fittings, plywood, MS sections, nails, rods, GSB, murum, putty, enamel, the two cement
brands) is an assumption set to be plausible for Pune in late 2026, not a quoted rate. Weights: MS angle 40x40x5
2.97 kg/m, flat 25x5 0.98 kg/m, ISMC 100 9.56 kg/m (standard section tables, 6 m length). Bulk fills use the same
4.2-4.5 t per brass rule of thumb as A3. Limits use A5 (target 0.975, walk-away 1.045 of mid incl GST).
Simulator: `Supplier.from_world` reads the base hidden file first, then wide_hidden.json; rates under Rs 100 are
shown and checked to the paisa.

## FW12: the finals cast and likely asks against public Pune rates, December 2026 (read 2026-12-13)

Public pages (all quote GST and freight position as stated; InfraLens pages are a 50-city aggregate "inferred from brand
premium" for brand rows, so indicative):
- TMT, Pune: "As of December 2026, Pune TMT prices have softened to ₹55 – ₹64 per kg at retail"; "₹54,400 – ₹55,500 per
  tonne trade band" (Jindal Panther value grades); 12 mm Fe500D rows ₹55-62 per kg by brand; "GST + freight additional."
  Tata nexarc, updated 3 Dec 2026. https://www.tatanexarc.com/steel/tmt-bars/tmt-bars-in-maharashtra/pune-price/
  InfraLens: TMT 12 mm Fe500D ₹64 per kg (₹61-67 dealer-to-retail), GST position not stated, 29 Nov 2026.
  https://infralens.in/prices/steel/pune
- Cement, Pune, per 50 kg bag, dealer-to-retail, 29 Nov 2026: UltraTech PPC ₹424 (402-446), UltraTech OPC 53 ₹455
  (432-478), ACC F2R PPC ₹408 (384-431), Ambuja Compocem PPC ₹405 (379-431), Ambuja Plus OPC 53 ₹444 (416-472), Shree
  Rockstrong PPC ₹390 (363-416). https://infralens.in/prices/cement/pune
- Pune aggregates per tonne, 29 Nov 2026: M-sand ₹2,100 (1,800-2,400), river sand ₹3,150 (2,800-3,500), plastering sand
  ₹2,400 (2,100-2,700), 20 mm ₹1,388 (1,091-1,684), 40 mm ₹1,254 (984-1,523), 10 mm ₹1,444, GSB ₹1,082 (868-1,296).
  https://infralens.in/prices/aggregates/pune
- Pune binding wire 18 gauge ₹63 per kg (59-66); red clay brick 9x4x3 ₹11 (9-12) per piece, 29 Nov 2026.
  https://infralens.in/prices/pune

Comparison (base world mid prices are ex-GST for TMT, sand, aggregates and wire; cement and bricks are retail):
- TMT 12 mm Fe500D: world mid ₹55,800/t ex-GST; cast openings ₹57,500-61,150, hidden floors ₹53,500-54,700. Inside the
  retail range ₹55-64/kg; the floors of S01 and S04 (₹53,500-53,600) were 1.5% under the trade-band floor of ₹54,400.
  CHANGE (cast only): `floor_min_ex_gst: 54400` in world/cast.py raises any cast floor below it; the base world's hidden
  file is unchanged. Cast floors are now ₹54,400-54,700 and openings ₹57,500-61,150.
- Cement: UltraTech PPC world ₹424 = public ₹424; ACC PPC ₹420 vs ₹408 (range 384-431); Ambuja PPC ₹415 vs ₹405
  (379-431); UltraTech OPC 53 ₹473 vs ₹455 (432-478); Ambuja OPC 53 ₹473 vs ₹444 (range tops at 472: 0.2% above, left as
  is); Shree PPC ₹398 vs ₹390 (363-416). No change.
- M-sand ₹2,100, river sand ₹3,150, 20 mm ₹1,388, binding wire ₹63: identical to the public figures. 10 mm ₹1,450 vs ₹1,444,
  40 mm ₹1,330 vs ₹1,254 (984-1,523): inside the ranges. No change. Red clay brick ex-GST ₹9 (₹9.45 with 5% GST) inside
  ₹9-12.
- Wide world only (not in the base world): plaster sand ₹1,850 was under the public range (2,100-2,700): now ₹2,400/t;
  GSB ₹880 was at the bottom edge (868-1,296): now ₹1,080/t. Rebuilt with build_wide.py; the base files are untouched.
Not checked: items a judge may ask for that no public Pune page was found for (tiles, pipes, plywood, paint, MS sections,
fittings): those wide-world prices stay assumptions (FW1). The Pune prices are November/early December page snapshots, not
quotes; the world is not a price feed.
