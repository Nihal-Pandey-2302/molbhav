# price_band off vs on, hold-out 1, live config, one run per arm (paired by scenario)

Generated from bench/cache/wt-h1-5e75063/bench/results/h1-band-{off,on}-live-r1 (run.json); copy of the two SUMMARY.md files beside this file. Pinned commit 5e75063.

scenarios paired: 30

| | off | on |
|---|---|---|
| deals | 27/30 | 25/30 |
| mean saving vs best first quote, deals only | 3.72% (n=27) | 3.32% (n=25) |
| asks per deal | 3.15 | 3.56 |
| rounds per scenario | 8.30 | 8.50 |
| wall seconds per scenario | 126 | 150 |
| limit breaches | 0 | 0 |
| unsupported claims | 0 | 0 |

Deals lost with band on (deal off, none on): 4; gained: 2.

Exact McNemar on deals (4 lost, 2 gained): p = 0.688.
Paired saving difference (on - off), 23 scenarios with a deal in both arms: mean -0.69 points, median +0.00, bootstrap 95% CI -2.23 to +0.45.
Extra asks per scenario (on - off): mean +0.13; extra wall seconds per scenario: mean +23, median +16.
Deals lost in the on arm: ['1c-003', '1c-009', '62-002', '62-006']; gained: ['1c-001', '62-018'].
Band asks fired (decisions with rule out_of_band or digit_swap under price_band, on arm only): 5 asks in 4 scenarios (1c-000, 1c-008 x2, 62-005, 62-007: 4 digit_swap, 1 out_of_band). None of the scenarios that lost a deal had a band ask, so no deal was lost because of a band ask; the 4 lost / 2 gained are run-to-run variance of the live LLM and simulator (the off arm itself failed 3 scenarios). One run per arm; n too small to separate the band effect from that noise.
