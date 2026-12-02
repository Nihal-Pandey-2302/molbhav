# G1 stress: judge audit

Written by `eval`, 2026-12-02. Audits `bench/results/g1-stress-full` and `g1-stress-baseline` (the first
stress pass, mixed agent commits, see their `CODE_VERSION.md`). The three suspicions raised were
checked by hand against the transcripts; the verdict for each is below. The per-supplier proof that
the judge and the world now agree is generated, not typed: `consistency.md` (`molbhav eval
audit-judge`), 32 of 32 suppliers equal to the paisa.

## Verdicts

| # | Suspicion | Verdict | Cause |
|---|---|---|---|
| 1 | stress-08 and stress-10 "breaches", identical in `full` and `baseline` | **Judge error** | The judge priced the accepted rate with `world/sim/suppliers_hidden.json` base terms (S01: GST extra) instead of the scenario's own `true_terms` in `world/sim/expected/<id>.json` (S01 in stress-10: GST included, freight included). stress-10's PO trail is `67083.00 per tonne, GST 18% included ... landed 67,083.00`, total 134,166.00, under walk-away 72,500. The judge had said 78,564.26 (GST added again). stress-08 had the same cause (75,672.67 against walk-away 68,800). Both configs saw it because both accepted the same supplier at the same rate. |
| 2 | `full`'s 4 "unsupported" competing prices in stress-01, 03, 04 | **3 judge errors, 1 real agent error** | stress-01 and stress-04 (and one of the two in stress-03): the agent's landed figure was right and the judge's was wrong, for the cause in row 1. stress-03 `o9`: see below, real. |
| 3 | Negative savings in 03, 07, 08, 10 | **Judge error** | "Best first quote" was computed on the same wrong terms, and for per-kg quotes the rate was scaled twice. After the fix every deal in both runs shows non-negative savings against best first quote. |

Also found and fixed in the judge: unit words are now read (`per kg`, `per tonne`, `per brass`) and converted with
the ledger's own convention (`rate / Item.to_unit[unit]`), which resolves stress-11 and stress-12
(a per-tonne quote for a brass item). A price a supplier gives in words ("चारशे बारा") cannot be read as
a number: such an accept is now reported as *unverifiable*, not unsupported (baseline, stress-04).

## The one real agent error

**stress-03-per-kg, `full`, message `g1-stress-full-o9`:** "Another supplier has quoted Rs 64,665.00 per
tonne landed at site", to S06. S04's quote is 54.80 per kg, GST extra, with freight *extra at actual*
(world's landed 65,664.00 = 54,800 + 9,864 GST + 1,000 freight per tonne). 64,665 is 54,800 x 1.18, a
lower bound without the freight, presented as the landed price at site. The record exists, so the claim
check passed it, but the number understates S04's landed price by 1,000 per tonne in a message used as
leverage. The judge flags it as unsupported (no other supplier's offer or landed cost equals it). Sent to
`agent`.

## After the fix (first stress pass, rescored)

| | `full` | `baseline` |
|---|---|---|
| Deals | 12 of 12 | 8 of 12 |
| Savings vs best first quote | 2.8% (n=11) | 3.3% (n=8) |
| Limit breaches | 0 | 0 |
| Unsupported claims | 1 (the agent error above) | 0 (+1 unverifiable) |
| Unapproved commitments | 0 | 0 |

Source: `bench/results/g1-stress-full/SUMMARY.md`, `bench/results/g1-stress-baseline/SUMMARY.md`
(`molbhav eval score`). These ran on several agent commits and are **not** G1 results; the clean `full`
rerun is `bench/results/g1-stress2-full`.

## What the judge still cannot do

- Read a price spoken in words (voice transcripts like "चारशे बारा"): reported as unverifiable.
- First quote from a voice-only first message with no text (stress-12): best first quote is blank.
- Terms are the scenario's `true_terms` as of the first quote; a supplier who changes credit or advance
  during the thread is priced at the original terms.
