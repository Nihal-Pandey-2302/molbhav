# Frontier-field fallback, offline (no model call, no spend)

Input: eval's `bench/results/cascade-eval-final-2026-12-14/results.jsonl` (184 dev inputs, `pred_today` = frontier lines after grounding, `pred_sie` = SIE's own reading with spans).
Rule tested: a field the frontier left empty (grounding dropped it) is filled from SIE's line when SIE's value has a span of its own field and the frontier held no different value.
Scored with eval's own scorer (`score_input`); the "before" figure reproduces eval's 2123/2457 (86.4%). Code: `src/molbhav/intake/fallback_offline.py`; data: `results.json`.

| rule | fields filled | right before -> after | net | harm |
|---|---|---|---|---|
| all fields | 68 | 2123 -> 2144 of 2457 (86.4 -> 87.3%) | +21 | 10 (5 wrong, 5 guess) |
| **categorical fields only** (freight, gst_included, gst_rate) | 59 | 2123 -> **2146** (86.4 -> **87.3%**) | **+23** | 2 (gst_included guessed on 2 PDFs whose label is None) |

Why categorical only: filling a **number** from SIE's reading was wrong 7 of 9 times (rate 4 wrong vs 1 right, qty 3 guesses, loading 1 wrong), all on voice and photo reads where SIE's figure
was a misread (56,250 read as 1,250; 68,900 as 4,800). The categorical fills gained 25 fields (freight +14, gst_included +9, gst_rate +3 scored) for 2 losses.

## What this says about the fallback you approved
- The offline evidence supports the fallback for categorical fields only. For a **rate** it does not: the other reader is wrong more often than right on exactly the voice and photo inputs where the frontier fails.
- Agent's live path already fills a dropped field from SIE's line (`filled_from_sie`, `grounded_intake.extract`); this offline run is that fill measured. So the +23 is what the live path
  already gets, not a new gain; eval's "today" column does not include that step.
- The remaining case (the tunnel trial's invented rate, 60050) is now handled one step earlier: with 26794fc the rules reader and Gemma agree on 59,350, so the turn never escalates. A fallback to Gemma's rate when
  the frontier's rate fails grounding would only matter when Gemma and the rules disagree, which is the case where the numbers above show the other reader is unreliable: ask instead.
- `pred_sie` is the rules/GLiNER reading, not Gemma's: eval's rows do not carry Gemma's lines, so a Gemma-sourced fill cannot be measured from them. It needs a run with Gemma lines stored (spend: Gemma only, a few cents).

Recommendation: do not add a rate fallback. Keep agent's categorical fill; leave a dropped rate disputed and ask.
