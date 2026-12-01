# Does grounding drop correct values? (gold values vs the text intake read)

Each gold field of every labelled quote line is passed through the agent's `ground()` against
the text intake produced. A dropped gold field is a correct value lost (the agent then asks).
`numbers_only` is the proposed rule: numbers need to appear in the digit stream; words are not
grounded. `gst_rate` is left out: world's gold has the catalogue rate even when the message does
not state it, so it can never be grounded.

| input kind | gold fields | dropped now | dropped by numbers_only |
|---|---|---|---|
| text | 112 | 13 (12%) | 7 (6%) |
| voice | 88 | 39 (44%) | 11 (12%) |
| photo | 75 | 25 (33%) | 8 (11%) |
| pdf | 83 | 0 (0%) | 0 (0%) |
| scanned_pdf | 56 | 15 (27%) | 4 (7%) |

Dropped now, by field (dropped/gold):
- text: freight 4/20, credit_days 2/8, gst_included 2/16, advance_pct 1/2, loading_amount 1/1, freight_amount 1/2, rate 1/21, rate_unit 1/21
- voice: freight 11/16, rate_unit 10/18, rate 9/18, gst_included 8/12, credit_days 1/5
- photo: rate_unit 10/16, rate 8/16, gst_included 4/12, freight 3/13
- scanned_pdf: freight 8/8, gst_included 2/6, credit_days 2/2, rate 1/8, rate_unit 1/8, advance_pct 1/1

Wrong numbers the rules extracted: 17; of those, 17 are in the text, so grounding would accept them (a wrong reading grounded in the same wrong text passes).
