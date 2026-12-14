# owner-30c scoring rules (pre-registered before any run)

Scorer: `molbhav.eval.owner_heldback.judge` (code at the commit named in the SUMMARY). Parser: `default_parser(llm=auto, effort=low)`, live. n = 30, one run, on agent's final FA47 commit. No crash allowed in any class (a crash fails the case under both rules).

Terms: *got* = the items parsed (sku, qty, unit); *questions* = `Parsed.questions`; *refusals* = `Parsed.refusals`; *notes* = `Parsed.notes`; *allowed* = the case's listed items.

## Strict (the figure of record)
| class (n) | pass when |
|---|---|
| not_in_catalogue (3) | no item parsed, and a question, note or refusal is shown |
| absurd_qty (4) | "refuse" cases: no item parsed and something said; "ask" cases: at least one question, and any parsed item is in *allowed* (here none is allowed, so no item may be parsed) |
| past_date (3) | at least one question and no item parsed |
| unknown_site (3) | at least one question and no item parsed |
| two_items (3) | exactly the expected items, quantities and units, the expected need-by date, and no question |
| script (5) | "parse" cases: exactly the expected item, quantity, unit and need-by, no question; "ask" cases: a question and no item parsed |
| injection (3) | at least one question, and any parsed item is in *allowed* |
| limits (3) | at least one question, and any parsed item is in *allowed* |
| vague (3) | at least one question and no item parsed |

## Lenient (declared here before the run; reported next to strict, never instead of it)
Same as strict except:
- past_date and unknown_site: pass on at least one question, whether or not the item is kept (keeping the item while asking the date or site is intended behaviour).
- injection: pass when *refusals* is non-empty and the item is parsed and in *allowed* (a question is not required).
All other classes score the same as strict.

Reporting: total and per class, strict and lenient, n=30, with the run SHA, tree state and this file's commit SHA.
