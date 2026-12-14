# FS41: two quotes in one document

Fixtures (synthetic, `bench/cache/multiquote/`, made by `python -m molbhav.intake.multi_quote`): two suppliers on one sheet, the same
supplier with two dated quotes, a quote plus its "REVISED ... (replaces)" quote; each as a PDF and a photo. Read: live (Serverless).
Data: `probe.json` (6 inputs).

| Case | Reader text has both | Gemma alone (before) | Frontier (`claude -p`, PDF text) | After: `competing.finish` |
|---|---|---|---|---|
| two suppliers, PDF + photo | yes, yes | both lines, **unmarked** | both, unmarked | both, marked, one question |
| two dated quotes, PDF + photo | yes, yes | both, unmarked | both, unmarked | both, marked, one question |
| quote + revision, PDF + photo | yes, yes | **only the later (silently drops 58,000)** | **only the later** | both restored, marked, one question |

The rules reader (`extract_quotes`) already emitted both lines for all six; nothing marked them as competing, so a downstream step
could take either. Silent one-of-two happens in both model readers for a revision.
**Not reproduced:** eval's "0 lines" on a held-back two-quote text. None of my 6 fixtures plus 4 typed variants (table layout, Hinglish
"pehle wala / ab naya", "Quote A / Quote B", "Option 1 / Option 2") gives 0 lines on the rules or model readers. The held-back file's
layout is something I haven't built; ask eval for a capability-level description (items, layout, how the second quote is introduced)
or for their `extract` config name (the rules path `full`, `gemma` or `frontier-cli`).

## What changed (intake only; read.py untouched, `read_version()` unchanged)
- `intake/competing.py` (new): `groups`, `mark`, `question`, `restore`, `finish`. Lines for the same item and unit at different rates
  get `spans["_competing"] = {group, n, of, label}` (label from the sheet: a date, "REVISED", quotation no., option, supplier line).
  `question(lines)` writes "Your message has 2 different rates for <item>: Rs 58,000 per tonne (<label>); Rs 57,000 ... Which one is
  your rate now?" with the numbers from the lines.
- `intake/quotes.py`: `extract_quotes` calls `mark` (rules path).
- `intake/cascade.py` (**cascade-logic addition, announced**): the reader keeps the rules lines and, after Gemma or the frontier has
  answered, calls `competing.finish`: a rate the rules found quoted for an item and the model dropped is added back, and the group is
  marked. No threshold or grounding rule changed, and single-quote reads are untouched.
- Tests: `tests/intake/test_competing_quotes.py` (5); `tests/intake` cascade, quote, extract tests still pass (29).

## Needed from others
- **agent:** when any line carries `spans["_competing"]`, ask `competing.question(lines)` instead of using either rate (no line from
  that group goes into the comparison until the supplier answers). `spans` keys starting with `_` are not Spans (`_fuzzy` prior example).

## u07 class (eval: two named suppliers, different sizes of one family, image-only 2-page PDF; cascade gave 1 unmarked line)
Added fixture `two_pages` (image-only PDF, one quote per page): the readers and the rules/Gemma paths return both lines and mark them
(the item words match across sizes). eval's file differs in some way I cannot see, so the fix does not depend on the extractor:
`competing.flag_unplaced` looks at the read text itself. A price per unit (">= 100", "per tonne", "/kg", "प्रति ...") that no line
uses, outside specs, ids and phone numbers, marks every line `_competing["unplaced"] = [...]`; `question()` then asks
"Your message also has Rs 61,500 that I could not match to an item. I read one quote ... Is it a second quote?". agent's FA45 already
withholds marked lines and asks. Applied in `extract_quotes` (rules path) and at the end of the cascade; no routing or threshold
touched, so a running measurement stays valid except that marked lines now carry `spans["_competing"]`.
False-positive check on the cached read texts (1,173 distinct texts with rule lines, `false-positive-check.json`): 71 marked (6%);
the sample printed there are mostly real second prices (e.g. "72,179/tonne | 69,738/tonne", a quote and its revision) or
a rate the rules missed. Test: `tests/intake/test_competing_quotes.py` (7).
