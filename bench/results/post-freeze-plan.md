# Post-freeze run schedule: freeze 2 (Thu 2026-12-17 21:00 IST) to F4 (Fri 2026-12-18 22:00)

Hand-written plan by eval, 2026-12-14. No scenario content: counts only. Every number is an estimate with its source; the real
figures come from `bench/results/` after each run. Holdout2 n = 28 (two retired). All runs are serial: one SIE job at a time
(`coord/SIE-BOOKING.md`), `nice -n 10`, at least 12 GB available before each.

## Basis of the estimates

- Wall per scenario: live 71 s, all-sie 44 s (h2-pilot-live-r1, h2-pilot-all-sie-r1, 3 scenarios each); full 135 s and baseline about 100 s (the hold-out 1 runs and the baseline dry run).
- claude-cli tokens per scenario: live 68k, all-sie 21k (Haiku simulator), full about 60k, baseline 55k (`bench/spend.jsonl` rows of those runs).
- "List-equivalent" = the same tokens priced at `spend.RATES` (claude-sonnet-5-5), as if they were API calls. The ledger records claude -p as $0, so the real Anthropic API spend of this plan is about $0; the list-equivalent is the worst case against the $180 cap. List-equivalent per scenario: live $0.21, all-sie $0.04, full $0.20, baseline $0.15; cascade-eval on 184 inputs was $13 (496 calls, 5.8M tokens).
- Serverless per scenario: about $0.0015 (all-sie pilot: $0.0044 for 3 scenarios); reads are cache hits, so Serverless is the Gemma calls only.

## Schedule

| # | Run | Starts (earliest) | SIE booking | Wall | claude-cli tokens | List-equiv. Anthropic | Serverless | Depends on |
|---|---|---|---|---|---|---|---|---|
| 0 | Freeze 2, clean tree, world's sim fingerprint, `read_version` check | Thu 21:00 | none | 15 min | 0 | $0 | $0 | coord; clean tree at the freeze SHA |
| 1 | holdout2 fill, live pass (42 reads: 26 pdf, 10 photo, 6 voice), then `holdout2-fillcheck` | 21:15 | none (Serverless) | 10 min | 0 | $0 | $0.15 | 0 |
| 2 | holdout2 fill, local pass (same 42 reads; voice 95 s each on CPU) + fillcheck + infra-scan probe (0 ReadCacheMiss) | 21:30 | local SIE, about 20 min | 20 min | 0 | $0 | $0 | 1; 12 GB free |
| 3 | arm `live` x3 (84 scenario-runs, MOLBHAV_SIM_WALKAWAY=1) | 22:00 | local SIE lock (conservative) | 1.7 h | 5.7M | $17.7 | $0.13 | 1, 2 pass; settings pre-registered |
| 4 | arm `all-sie` x3 (84) | 23:45 | as above | 1.0 h | 1.8M | $3.6 | $0.13 | 3 |
| 5 | arm `full` x2 (56) | 00:45 | local SIE | 2.1 h | 3.4M | $11.2 | $0.1 | 2 |
| 6 | arm `baseline` x2 (56) | 02:50 | local SIE | 1.6 h | 3.1M | $8.3 | $0 | 2 |
| 7 | `infra-scan`, `holdout2-final`, `cost-per-neg`, langq + 20 hand reads, band precision (sie's `score_asks` on the judged asks), answer card, `f3-gate` re-run | 04:30 | none | 1.0 h | small | under $1 | $0 | 3-6 |
| 8 | world slot 10: quiet absolute latency run (n=5 x2); nothing else may run | 05:30 | local SIE, exclusive | 0.7 h | 0 | $0 | about $0.2 | 7 done |
| 9 | FE21: live red team, 16 fixtures (`rt-final-*`, `rtcompare`), then dev stress-01..12 (`stress-final-full`); `bench/final-slot.sh <sha>` | 06:15 | local SIE + Serverless | 0.7 h | 2.0M | $2.8 | $0.6 | 7; read-cache misses 0 on dev inputs |
| 10 | ~~Cascade rerun~~ DROPPED (DECISIONS 2026-12-14 21:55): the holdout2 `live` arms (cascade on) give the reader cell accuracy per arm on the final logic (`holdout2-final`, section "Reader cell accuracy per arm"); the deck labels `cascade-eval-final` as before d374001 | | | | | | | |
| 11 | agent slot 9: FA41 live (5 rounds) | 07:00 | local SIE | 15 min | 0.1M | $0.2 | $0.05 | none |
| 12 | ship: video and deck inputs (five demo runs, storyboard, judges-day config check) | 07:15 | local SIE | 2 h | 0.7M | $3 | $0.3 | 7-11 |
| | Buffer for reruns after infra hits (each arm rerun is 1-2 h) | to Fri 22:00 | | about 11 h free | | | | |

Order is the critical path: fills, then arms 3-6 (6.4 h), then the one quiet latency window, then FE21. Everything
finishes about Fri 09:15 on the estimates; 11-12 h remain before F4, so two arm reruns still fit.

## Running total against the caps (estimates)

| after | Anthropic list-equiv. added | Anthropic total (so far $10.16) | Serverless added | Serverless total (so far $6.38) |
|---|---|---|---|---|
| fills (1-2) | 0 | $10.16 | $0.15 | $6.53 |
| arms (3-6) | $40.8 | $50.97 | $0.36 | $6.89 |
| post-processing (7) | $1 | $51.97 | 0 | $6.89 |
| world slot 10 (8) | 0 | $51.97 | $0.2 | $7.09 |
| FE21 (9) | $2.8 | $54.77 | $0.6 | $7.69 |
| cascade rerun (10) | dropped | $54.77 | dropped | $7.69 |
| FA41 (11) | $0.2 | $54.97 | $0.05 | $7.74 |
| ship inputs (12) | $3 | $57.97 | $0.3 | $8.04 |

Anthropic: $58 of $180 even if every claude -p token were billed (real API spend about $0). Serverless: $8.04 against the $11 run stop (the overall stop is $15; $4 reserved for the judges), upper-bound estimates; a rerun of one arm adds about $0.1.

## What does not fit, or needs a decision

1. **Serverless stop (decided, DECISIONS 2026-12-14 21:05).** `SIE_STOP_USD` default is now 15 (`spend.py`). Every post-freeze run starts with `SIE_STOP_USD=11` (cumulative ledger total), so the plan's $8.04 estimate has $2.96 of margin under 11 and about $4 stays for the judges' sessions Sat-Sun (`demo/final_day.py` LAUNCH_ENV uses 15). The cascade rerun (step 10) is dropped (DECISIONS 21:55): the holdout2 arms report reader cell accuracy per arm instead.
2. **Dirty tree.** The fill gate refuses a dirty tree (it did on 12-14 20:17). Coord calls the clean-tree freeze at Thu 21:00; the freeze-2 commit must be clean for the six reader files and the three settings files.
3. **World's exclusive window.** World's latency run (step 8) cannot overlap anything else on the SIE; the schedule gives it 05:30-06:15. If world wants a different time it must be between arms or after step 7.
4. **Overnight.** Steps 3-6 run about 6.4 h; they need the laptop awake. The eval session is the one between arms: it starts each arm and reads the infra scan before the next. Arms are started one after another by one eval session with a background job per arm; an arm with infra hits is rerun, not scored.
5. **Not in this plan:** README line edits (ship, after 7 and 9), the answer card text (ship), any new SIE or LLM work agent or sie add after freeze 2.

6. **Engine for the deck's hold-out slots.** `deck.json` reads its hold-out row for `FINAL_ENGINE` (`molbhav.eval.deck_numbers.FINAL_ENGINE`, env `MOLBHAV_FINAL_ENGINE`, default `live`). The engine is chosen at F4 from the holdout2 matched arms plus world's slot 10; set the variable and re-run `eval deck-numbers` then.
