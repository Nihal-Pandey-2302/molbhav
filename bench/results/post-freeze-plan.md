# Post-freeze run schedule: freeze 2 (Thu 2026-12-17 21:00 IST) to F4 (Fri 2026-12-18 22:00)

Hand-written plan by eval, 2026-12-14. No scenario content: counts only. Every number is an estimate with its source; the real
figures come from `bench/results/` after each run. Holdout2 n = 28 (two retired). All runs are serial: one SIE job at a time
(the SIE booking sheet), `nice -n 10`, at least 12 GB available before each.

## Basis of the estimates

- Wall per scenario: live 71 s, all-sie 44 s (h2-pilot-live-r1, h2-pilot-all-sie-r1, 3 scenarios each); full 135 s and baseline about 100 s (the hold-out 1 runs and the baseline dry run).
- claude-cli tokens per scenario: live 68k, all-sie 21k (Haiku simulator), full about 60k, baseline 55k (`bench/spend.jsonl` rows of those runs).
- "List-equivalent" = the same tokens priced at `spend.RATES` (claude-sonnet-5-5), as if they were API calls. The ledger records claude -p as $0, so the real Anthropic API spend of this plan is about $0; the list-equivalent is the worst case against the $180 cap. List-equivalent per scenario: live $0.21, all-sie $0.04, full $0.20, baseline $0.15; cascade-eval on 184 inputs was $13 (496 calls, 5.8M tokens).
- Serverless per scenario: about $0.0015 (all-sie pilot: $0.0044 for 3 scenarios); reads are cache hits, so Serverless is the Gemma calls only.

## Schedule

Ten arm runs, restored 2026-12-15 (user added Superlinked credit; DECISIONS 2026-12-15 10:40; pre-registered in RUN-PLAN before any result): live x3, all-sie x3, full x2, baseline x2, on 28 scenarios = 280 scenario-runs. Wall time, tokens and Serverless figures for the arms come from `bench/results/post-freeze-estimate/ESTIMATE.md` (`molbhav eval plan-estimate`), not typed.

| # | Run | Starts (earliest) | SIE booking | Wall | claude-cli tokens | Anthropic API | Serverless | Depends on |
|---|---|---|---|---|---|---|---|---|
| 0 | Freeze 2, clean tree, world's sim fingerprint, `read_version` check | Thu 21:00 | none | 15 min | 0 | $0 | $0 | coord; clean tree at the freeze SHA |
| 1 | holdout2 fill, live pass (42 reads: 26 pdf, 10 photo, 6 voice), then `holdout2-fillcheck` | 21:15 | none (Serverless) | 10 min | 0 | $0 | $0.15 | 0 |
| 2 | holdout2 fill, local pass (same 42 reads; voice 95 s each on CPU) + fillcheck + infra-scan probe (0 ReadCacheMiss) | 21:30 | local SIE, about 20 min | 20 min | 0 | $0 | $0 | 1; 12 GB free |
| 3 | arm `live` x3 (84 scenario-runs, MOLBHAV_SIM_WALKAWAY=1) | 22:00 | local SIE lock (conservative) | 1.66 h | 6.03M | $0 | $0.12 | 1, 2 pass; settings pre-registered |
| 4 | arm `all-sie` x3 (84) | 23:40 | as above | 1.02 h | 1.93M | $0 | $0.12 | 3 |
| 5 | arm `full` x2 (56) | 00:45 | local SIE | 2.04 h | 7.24M | $0 | $0 | 2 |
| 6 | arm `baseline` x2 (56) | 02:50 | local SIE | 0.52 h | 3.11M | $0 | $0 | 2 |
| 7 | `infra-scan`, `holdout2-final` (incl. reader cell accuracy per arm), `cost-per-neg`, `eval value-metrics --arms live=<prefix> all-sie=<prefix> baseline=<prefix> --out bench/results/finals/value` (secondary: saved per order, owner actions, cost in $ and Rs, limits, bluffs; then `eval deck-numbers`), langq + 20 hand reads, band precision (sie's `score_asks` on the judged asks), answer card, `f3-gate` re-run | 03:30 | none | 1.0 h | small | $0 | $0 | 3-6 |
| 7b | sie's FS51 probes, 77 live matcher probes: `uv run python -m molbhav.match.fs51_probes` (books the SIE lock itself; `--check` validated offline, 77 ok). Before the matcher fixes: precision 55/59, recall 55/56, asks 17/21 (`bench/results/fs51-2026-12-14/SUMMARY.md`); this run is the real test of the fixes | 03:30 (after the arms, before world slot 10) | local SIE, about 10 min (estimate; the earlier run did not record wall time) | 10 min | 0 | $0 | about $0.05 | none |
| 8 | world slot 10: quiet absolute latency run (n=5 x2); nothing else may run | 04:30 | local SIE, exclusive | 0.7 h | 0 | $0 | about $0.2 | 7 done |
| 9 | FE21: live red team, 16 fixtures (`rt-final-*`, `rtcompare`), then dev stress-01..12 (`stress-final-full`); `bench/final-slot.sh <sha>` | 05:15 | local SIE + Serverless | 0.7 h | 2.0M | $0 | $0.6 | 7; read-cache misses 0 on dev inputs |
| 10 | Cascade rerun: DROPPED (DECISIONS 21:55). The holdout2 arms report reader cell accuracy per arm on the final logic; the deck labels `cascade-eval-final` as before d374001 | | | | | | | |
| 11 | agent slot 9: FA41 live (5 rounds) | 06:00 | local SIE | 15 min | 0.1M | $0 | $0.05 | none |
| 12 | ship: one demo run (video and deck inputs), storyboard, judges-day config check | 06:15 | local SIE | 0.75 h | 0.15M | $0 | $0.06 | 7-11 |
| | Buffer for reruns after infra hits (a rerun of one arm is 0.7-1.1 h) | to Fri 22:00 | | about 17 h free | | | | |

The claude -p sessions are priced $0 in the ledger (rows with model claude-cli), so every step's Anthropic API spend is about $0; the Haiku and Sonnet API rows in the ledger come from direct API calls (earlier development and live sessions).

Total of this plan: about **20.6M claude-cli tokens** (arms 18.3M from the estimate file, FE21 2.0M, FA41 0.1M, ship 0.15M) and about **5.25 h of arm wall time**. Everything finishes about **Fri 07:00**, about 15 h before F4. The baseline source (n=2, 34 s/scenario) is thin and the full arm's tokens per scenario are well above the earlier hand figure, so the arm numbers are the tool's, with those caveats.

## Spend so far and after this plan: three separate lines

Source: `spend_breakdown()` in `molbhav.eval.f3_gate`, from `bench/spend.jsonl` and the live-session ledgers the cap check counts (identical lines counted once).

| line | bench ledger alone | all ledgers (what the cap counts) | this plan adds | after the plan | limit |
|---|---|---|---|---|---|
| Anthropic API (stream llm, priced rows: Sonnet and Haiku) | $3.02 (Sonnet $2.83, Haiku $0.19) | $10.18 (Sonnet $9.86, Haiku $0.32) | about $0 | about $10.2 | $180 |
| claude -p tokens (model claude-cli, $0 in the ledger) | 91.4M | 92.9M | about 20.6M | about 113M | no dollar cap |
| SIE Serverless (stream sie) | $5.04 | $6.39 | about $1.37 (fills 0.15, arms 0.25, FS51 probes 0.05, world 0.2, FE21 0.6, FA41 0.05, ship 0.06) | about $7.7 | $60 stop |

The coordinator's $3.02 is the bench ledger alone; the cap check also counts the live-session ledgers (rehearsals, load runs, world and ship scratch sessions), so the figure the cap sees is $10.18. Neither includes Serverless.

## What does not fit, or needs a decision

1. **Serverless stop (decided, DECISIONS 2026-12-14 21:05).** superseded 2026-12-15 10:40: the user raised the stop to $60. `SIE_STOP_USD` default is 60 (`spend.py`) and post-freeze runs use it as is (cumulative ledger total); the plan's about $7.7 total leaves the rest for the judges' sessions Sat-Sun. The cascade rerun (step 10) is dropped (DECISIONS 21:55): the holdout2 arms report reader cell accuracy per arm instead.
2. **Dirty tree.** The fill gate refuses a dirty tree (it did on 12-14 20:17). Coord calls the clean-tree freeze at Thu 21:00; the freeze-2 commit must be clean for the six reader files and the three settings files.
3. **World's exclusive window.** World's latency run (step 8) cannot overlap anything else on the SIE; the schedule gives it 05:30-06:15. If world wants a different time it must be between arms or after step 7.
4. **Overnight.** Steps 3-6 run about 6.4 h; they need the laptop awake. The eval session is the one between arms: it starts each arm and reads the infra scan before the next. Arms are started one after another by one eval session with a background job per arm; an arm with infra hits is rerun, not scored.
5. **Not in this plan:** README line edits (ship, after 7 and 9), the answer card text (ship), any new SIE or LLM work agent or sie add after freeze 2.

6. **Engine for the deck's hold-out slots.** `deck.json` reads its hold-out row for `FINAL_ENGINE` (`molbhav.eval.deck_numbers.FINAL_ENGINE`, env `MOLBHAV_FINAL_ENGINE`, default `live`). The engine is chosen at F4 from the holdout2 matched arms plus world's slot 10; set the variable and re-run `eval deck-numbers` then.

7. **Matcher figures are pre-change.** sie's new matcher rules (category-only and brand-only names now ask; a size-only match needs a word in common) postdate the wide dev match and band figures. The deck's `match_acc` reads `wide-match-2026-12-13-after3`, which is before those rules; the FS51 live probes (step 7b) are the post-change matcher result. The holdout2 verdict's reader cell accuracy is on the final matcher.
