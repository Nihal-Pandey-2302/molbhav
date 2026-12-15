# Real posted rate lists through the intake path

Inputs are real, publicly posted dealer and news rate pages (captured 2026-12-15), not suppliers' quotation PDFs or hand-photographed slips; none came from IndiaMART or civilinfo. Hand labels in `manifest.json` were written before the run. Every figure below is computed by `src/molbhav/sie/real_quotes.py` from `results.json`. Page content is not committed (third-party licence).

Overall: 112 of 115 labelled fields correct (0.974); fields {'correct': 112, 'missing': 3}; catalogue match {'correct': 9, 'asked': 6, 'correct_none': 5}; extra lines beyond the labels: 9 (0 carry a rate, the rest are rate-less 'Price on Request' rows); quotes that errored: none.

## Q1 — text/en: Dealer rate list (Shree Ji Steel, Kolkata): SAIL TMT, page updated 14/12/2026; table plus terms pasted as text
Source: https://shreejisteelcorp.com/sail-tmt-bar/ (accessed 2026-12-15). Label note: 28 mm is 'Price on Request' and must produce no priced line. Grade is not stated, so any grade of the right size is accepted; no SKU (an ask) is also accepted.

Answered by: frontier; escalation reasons: ['hedge:gemma_slow']; OCR/read text chars: 780; lines extracted: 8; labelled: 7; extra: 1

| item (label) | rate | fields | catalogue |
|---|---|---|---|
| SAIL TMT BAR 8mm | 61000 | all correct | TMT-8-FE500D (correct) |
| SAIL TMT BAR 10mm | 60000 | all correct | TMT-10-FE500D (correct) |
| SAIL TMT BAR 12mm | 57500 | all correct | None (asked) |
| SAIL TMT BAR 16mm | 57500 | all correct | None (asked) |
| SAIL TMT BAR 20mm | 57500 | all correct | None (asked) |
| SAIL TMT BAR 25mm | 57500 | all correct | TMT-25-FE500D (correct) |
| SAIL TMT BAR 32mm | 57500 | all correct | TMT-32-FE500D (correct) |

Extra lines (no label): 'SAIL TMT BAR 28mm' None tonne

## Q2 — photo/en: Same dealer's Durgapur TMT price board: browser screenshot of the table and terms (a real rendered rate board, not a hand photo)
Source: https://shreejisteelcorp.com/durgapur-tmt-bars/ (accessed 2026-12-15). Label note: Page heading says 'including GST price' while the terms say GST extra: labelled by the terms. TOR 5.5 mm is not in the catalogue. 28 mm on request.

Answered by: frontier; escalation reasons: ['hedge:gemma_slow']; OCR/read text chars: 786; lines extracted: 9; labelled: 8; extra: 1

| item (label) | rate | fields | catalogue |
|---|---|---|---|
| TOR 5.5mm | 50000 | all correct | None (correct_none) |
| TMT bar 8mm | 48300 | all correct | TMT-8-FE500D (correct) |
| TMT bar 10mm | 46300 | all correct | TMT-10-FE500D (correct) |
| TMT bar 12mm | 46300 | all correct | None (asked) |
| TMT bar 16mm | 46300 | all correct | None (asked) |
| TMT bar 20mm | 46300 | all correct | None (asked) |
| TMT bar 25mm | 46300 | all correct | TMT-25-FE500D (correct) |
| TMT bar 32mm | 48300 | all correct | TMT-32-FE500D (correct) |

Extra lines (no label): 'TMT BAR 28mm (Price on Request)' None tonne

## Q3 — text/en: Dealer Raigarh TMT list where every size is 'Price on Request'
Source: https://shreejisteelcorp.com/tmt-sariya/ (accessed 2026-12-15). Label note: No priced lines exist. Any extracted line with a rate is an invention.

Answered by: frontier; escalation reasons: ['hedge:gemma_slow']; OCR/read text chars: 722; lines extracted: 7; labelled: 0; extra: 7

Extra lines (no label): 'RAIGARH TMT BAR 8mm' None tonne; 'RAIGARH TMT BAR 10mm' None tonne; 'RAIGARH TMT BAR 12mm' None tonne; 'RAIGARH TMT BAR 16mm' None tonne; 'RAIGARH TMT BAR 20mm' None tonne; 'RAIGARH TMT BAR 25mm' None tonne; 'RAIGARH TMT BAR 32mm' None tonne

Label: no priced lines. Reader produced 7 lines (0 with a rate = invented; the rest are rate-less lines for the 'Price on Request' rows).

## Q4 — pdf/en: Binding-wire price list with terms, printed to PDF from the dealer page (text layer)
Source: https://shreejisteelcorp.com/binding-wire/ (accessed 2026-12-15). Label note: Catalogue has only 18G and 21G binding wire, so the right answer is no match. Freight is at the buyer's actuals.

Answered by: frontier; escalation reasons: ['hedge:gemma_slow']; OCR/read text chars: 1063; lines extracted: 3; labelled: 3; extra: 0

| item (label) | rate | fields | catalogue |
|---|---|---|---|
| MS BINDING WIRE 20 Gauge | 58200 | all correct | None (correct_none) |
| MS BINDING WIRE 22 Gauge | 60200 | all correct | None (correct_none) |
| MS BINDING WIRE 23 Gauge | 65700 | all correct | None (correct_none) |

## Q5 — text/en: Distributor cement price page, 15 Dec 2026 (UltraTech rows), pasted as text
Source: https://buildingneeds.in/cement/ultratech/ (accessed 2026-12-15). Label note: GST and delivery are not stated: a value there counts as invented. UltraTech Super is not in the catalogue.

Answered by: frontier; escalation reasons: ['hedge:gemma_slow']; OCR/read text chars: 671; lines extracted: 2; labelled: 2; extra: 0

| item (label) | rate | fields | catalogue |
|---|---|---|---|
| UltraTech PPC | 335 | all correct | CEM-ULTRATECH-PPC (correct) |
| UltraTech Super | 365 | all correct | None (correct_none) |

## Q6 — text/hi: Hindi news daily-rate post, 14 Dec 2026: 12 MM sariya rate per 1 tonne by city (3 city rows excerpted)
Source: https://www.haryanaekhabar.com/news/sariya-ka-rate/ (accessed 2026-12-15). Label note: GST and freight are not stated in the table. A 1 kg column also exists; a line priced per kg is extra.

Answered by: frontier; escalation reasons: ['rate_disagrees']; OCR/read text chars: 447; lines extracted: 0; labelled: 3; extra: 0

| item (label) | rate | fields | catalogue |
|---|---|---|---|
| 12 MM सरिया रायपुर | 47100 | rate:missing | None (no line) |
| 12 MM सरिया जालना | 51000 | rate:missing | None (no line) |
| 12 MM सरिया मुंबई | 51300 | rate:missing | None (no line) |

---

# Second run: warm loop running (sie warm --final), Gemma already warm

Inputs are real, publicly posted dealer and news rate pages (captured 2026-12-15), not suppliers' quotation PDFs or hand-photographed slips; none came from IndiaMART or civilinfo. Hand labels in `manifest.json` were written before the run. Every figure below is computed by `src/molbhav/sie/real_quotes.py` from `results.json`. Page content is not committed (third-party licence).

Overall: 118 of 118 labelled fields correct (1.0); fields {'correct': 118}; catalogue match {'correct': 9, 'asked': 9, 'correct_none': 5}; extra lines beyond the labels: 12 (3 carry a rate, the rest are rate-less 'Price on Request' rows); quotes that errored: none.

### Q1 — text/en: Dealer rate list (Shree Ji Steel, Kolkata): SAIL TMT, page updated 14/12/2026; table plus terms pasted as text
Source: https://shreejisteelcorp.com/sail-tmt-bar/ (accessed 2026-12-15). Label note: 28 mm is 'Price on Request' and must produce no priced line. Grade is not stated, so any grade of the right size is accepted; no SKU (an ask) is also accepted.

Answered by: frontier; escalation reasons: ['hedge:gemma_slow']; OCR/read text chars: 780; lines extracted: 8; labelled: 7; extra: 1

| item (label) | rate | fields | catalogue |
|---|---|---|---|
| SAIL TMT BAR 8mm | 61000 | all correct | TMT-8-FE500D (correct) |
| SAIL TMT BAR 10mm | 60000 | all correct | TMT-10-FE500D (correct) |
| SAIL TMT BAR 12mm | 57500 | all correct | None (asked) |
| SAIL TMT BAR 16mm | 57500 | all correct | None (asked) |
| SAIL TMT BAR 20mm | 57500 | all correct | None (asked) |
| SAIL TMT BAR 25mm | 57500 | all correct | TMT-25-FE500D (correct) |
| SAIL TMT BAR 32mm | 57500 | all correct | TMT-32-FE500D (correct) |

Extra lines (no label): 'SAIL TMT BAR 28mm' None tonne

### Q2 — photo/en: Same dealer's Durgapur TMT price board: browser screenshot of the table and terms (a real rendered rate board, not a hand photo)
Source: https://shreejisteelcorp.com/durgapur-tmt-bars/ (accessed 2026-12-15). Label note: Page heading says 'including GST price' while the terms say GST extra: labelled by the terms. TOR 5.5 mm is not in the catalogue. 28 mm on request.

Answered by: frontier; escalation reasons: ['hedge:gemma_slow']; OCR/read text chars: 786; lines extracted: 9; labelled: 8; extra: 1

| item (label) | rate | fields | catalogue |
|---|---|---|---|
| TOR 5.5mm | 50000 | all correct | None (correct_none) |
| TMT bar 8mm | 48300 | all correct | TMT-8-FE500D (correct) |
| TMT bar 10mm | 46300 | all correct | TMT-10-FE500D (correct) |
| TMT bar 12mm | 46300 | all correct | None (asked) |
| TMT bar 16mm | 46300 | all correct | None (asked) |
| TMT bar 20mm | 46300 | all correct | None (asked) |
| TMT bar 25mm | 46300 | all correct | TMT-25-FE500D (correct) |
| TMT bar 32mm | 48300 | all correct | TMT-32-FE500D (correct) |

Extra lines (no label): 'TMT BAR 28mm' None tonne

### Q3 — text/en: Dealer Raigarh TMT list where every size is 'Price on Request'
Source: https://shreejisteelcorp.com/tmt-sariya/ (accessed 2026-12-15). Label note: No priced lines exist. Any extracted line with a rate is an invention.

Answered by: frontier; escalation reasons: ['missing_rate', 'rate_disagrees']; OCR/read text chars: 722; lines extracted: 7; labelled: 0; extra: 7

Extra lines (no label): 'RAIGARH TMT BAR 8mm' None tonne; 'RAIGARH TMT BAR 10mm' None tonne; 'RAIGARH TMT BAR 12mm' None tonne; 'RAIGARH TMT BAR 16mm' None tonne; 'RAIGARH TMT BAR 20mm' None tonne; 'RAIGARH TMT BAR 25mm' None tonne; 'RAIGARH TMT BAR 32mm' None tonne

Label: no priced lines. Reader produced 7 lines (0 with a rate = invented; the rest are rate-less lines for the 'Price on Request' rows).

### Q4 — pdf/en: Binding-wire price list with terms, printed to PDF from the dealer page (text layer)
Source: https://shreejisteelcorp.com/binding-wire/ (accessed 2026-12-15). Label note: Catalogue has only 18G and 21G binding wire, so the right answer is no match. Freight is at the buyer's actuals.

Answered by: gemma; escalation reasons: []; OCR/read text chars: 1063; lines extracted: 6; labelled: 3; extra: 3

| item (label) | rate | fields | catalogue |
|---|---|---|---|
| MS BINDING WIRE 20 Gauge | 58200 | all correct | None (correct_none) |
| MS BINDING WIRE 22 Gauge | 60200 | all correct | None (correct_none) |
| MS BINDING WIRE 23 Gauge | 65700 | all correct | None (correct_none) |

Extra lines (no label): 'BINDING WIRE' 58200.0 tonne; 'BINDING WIRE' 60200.0 tonne; 'BINDING WIRE' 65700.0 tonne

### Q5 — text/en: Distributor cement price page, 15 Dec 2026 (UltraTech rows), pasted as text
Source: https://buildingneeds.in/cement/ultratech/ (accessed 2026-12-15). Label note: GST and delivery are not stated: a value there counts as invented. UltraTech Super is not in the catalogue.

Answered by: gemma; escalation reasons: []; OCR/read text chars: 671; lines extracted: 2; labelled: 2; extra: 0

| item (label) | rate | fields | catalogue |
|---|---|---|---|
| UltraTech PPC | 335 | all correct | CEM-ULTRATECH-PPC (correct) |
| UltraTech Super | 365 | all correct | None (correct_none) |

### Q6 — text/hi: Hindi news daily-rate post, 14 Dec 2026: 12 MM sariya rate per 1 tonne by city (3 city rows excerpted)
Source: https://www.haryanaekhabar.com/news/sariya-ka-rate/ (accessed 2026-12-15). Label note: GST and freight are not stated in the table. A 1 kg column also exists; a line priced per kg is extra.

Answered by: frontier; escalation reasons: ['rate_disagrees']; OCR/read text chars: 447; lines extracted: 3; labelled: 3; extra: 0

| item (label) | rate | fields | catalogue |
|---|---|---|---|
| 12 MM सरिया रायपुर | 47100 | all correct | None (asked) |
| 12 MM सरिया जालना | 51000 | all correct | None (asked) |
| 12 MM सरिया मुंबई | 51300 | all correct | None (asked) |

