# Multi-field drops in FW30 (slot 8, pinned 68bb2d2; world/cache/fw30/{final-r2,final-r3,gskip-r1,gskip-r2}/live/*/audit.jsonl)

Source: every `grounding` audit row with `dropped` non-empty. 177 turns, 429 dropped fields, 314 of them still empty after the rules/SIE refill.

| answered by | turns with drops | what is dropped |
|---|---|---|
| frontier (escalated) | 92 | rate_unit 75, rate 59, freight 45, gst_included 38, credit_days 34, advance_pct 33, qty 24, qty_unit 24 (net lost after refill: most of them) |
| gemma | 75 | freight 53 (36 refilled by the rules reader as "included", 17 lost), rate_unit 12, advance_pct 8 |

Gemma's own `gemma_dropped` is empty on these turns (it was 1 rate / 2 credit_days in 165 turns), so the drops are made by **agent's strict
grounding (`negotiate/grounded_intake.ground`) on what the answering model returned**, not by Gemma's grounding in `gemma_extract`.

## Two concrete defects, reproduced with `ground_zero_probe.py` (output next to it)
1. **A stated zero is dropped.** "advance लागत नाही आणि credit days नाहीत" -> `advance_pct` and `credit_days` dropped (value lost; the
   supplier did state them). `gemma_extract.zero_in_words` already handles this for Gemma's own grounding; `ground` has no such rule.
2. **A zero is kept on the wrong evidence.** "Payment 25% advance, baaki credit days 0": `advance_pct=0` is accepted because some other 0 is in the
   text. S05-TMT-12-FE500D-r1 (final-r?, live-20261214-043707-ee4d) saved `advance_pct: 0` with its span on the "0" of "credit days 0", while the
   rules reader said 25.0 (the disagreement is logged: "advance_pct: frontier 0 vs sie 25.0", 2 in all). The frontier's value won. This is the unsafe direction.

## What I cannot see
The audit has the dropped field names but not the values the model returned, so I cannot say, per row, whether a frontier `rate` drop was a
model invention or a format mismatch. For S05 a correct line grounds cleanly (`ground` returns [] for rate 59250 vs "59,250"), so the
frontier's line on that turn must have carried values the text does not support (qty, gst_included, a different rate) and the rules reader refilled
rate and credit_days from the text. Needed: agent logs `dropped_values` (field: value) with the grounding row.

## Other findings from the same rows
- 54 frontier-vs-rules disagreements: brand 19 (the rules reader returns a supplier name as the brand: sie bug, mine), rate 12, qty 5, freight 4,
  qty_unit 4, grade 3. The frontier wins every time; rate disagreements (12) are the ones that matter.
