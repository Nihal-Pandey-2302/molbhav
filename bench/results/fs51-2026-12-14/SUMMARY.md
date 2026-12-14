# FS51: judge-typed item names (77 probes)

- precision (answered correct): 55/59
- recall (SKU expected, SKU given): 55/56
- asks correct (expected ask, got ask): 17/21
- by category: {'tmt': '24/24', 'cement': '19/20', 'aggregate': '8/8', 'sand': '8/9', 'wire': '4/4', 'block': '3/3', 'cover': '2/3', 'out': '4/6'}

## Wrong answers (answered a different SKU, or answered when it should ask)
- 'अल्ट्राटेक सिमेंट': expected None, got CEM-ULTRATECH-PPC (0.731) [PPC and OPC53 both exist]
- 'sand': expected None, got SAND-MSAND (0.72) [M-sand or river sand]
- 'plywood 18 mm': expected None, got WIRE-BIND-18G (0.501) [not in the catalogue]
- 'ultratech ppc 25 kg': expected None, got CEM-ULTRATECH-PPC (0.219) [catalogue has the 50 kg bag only; judgement]

## Missed (expected a SKU, asked)
- 'kavar block': expected COVER-25 (below score threshold, score 0.514)

Source: results.json (written by fs51_probes.py). Probe set written from the catalogue, not from holdout data.
