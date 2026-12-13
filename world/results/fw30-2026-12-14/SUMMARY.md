# FW30: final-config load rehearsal, 5 judge sessions at once (2026-12-14)

Driver: `uv run python -m molbhav.world.judge_driver --n 5 --parallel 5 --engine <e> --out world/cache/fw30/<arm>` (MOLBHAV_WORLD=wide, nice -n 10, script world/cache/fw30 chain). Raw data: `world/cache/fw30/<arm>/` (findings.json, session-NN.json, live/*/audit.jsonl, run.db). All five arms exited 0 (world/cache/fw30-progress.log).

- **Candidate** = `--settings '{"combined_read": true, "guard_skip": true}'`, MOLBHAV_HEDGE_S=6 (cascade on by default), SIE_SERVERLESS_SUBSTITUTES=rerank.
- **Baseline** = combined_read, guard_skip and the rerank substitute off. The cascade was ON in the baseline arms too: live sessions take it from the `cascade` request setting (default on, plan.py:141), not from MOLBHAV_CASCADE, which I set to off and which had no effect. The baseline arms' `answered_by` counts (gemma and frontier) confirm it. So the candidate-vs-baseline gap measures combined_read + guard_skip + rerank, not the cascade.
- **Concurrency is 5 sessions at once** for every arm. These are the n=5 numbers; n=1 and n=3 were not run in FW30 (agent's FA33 has those).
- "Turn seconds" is the wait between a supplier message and the agent's reply, over all measured turns of the 5 sessions (findings.json `turn_s_p50`/`turn_s_p95`; max from the per-session `turn_s_all`).
- Each arm started in turn on the commit shown (HEAD moved between arms because other sessions committed; all include the cascade fix 1e56355 and eval's spend-check cache 0375e4e). An earlier first attempt (started 02:52, old cascade code) was discarded: `world/cache/fw30-old/`, not used.
- **cascade_error: 0 in every arm.** Count source: grounding lines in each session's `audit.jsonl` (`args.cascade.reasons` containing `cascade_error`), because these runs predate agent's persisted record (7a0c981). All arms: 0 matches over 14 to 28 cascade-bearing grounding lines. The record `cascade_error` itself is "not persisted for this run".
- "Deals": no session reached a placed order in FW30 by design (approve: auto-deny, runs park at the owner's approval). `deals` below is final status per session: `waiting_owner` = reached an order held for approval, `done` = finished without one.
- No freezes, silent holds, unsupported claims or wrong deals in any arm. One limit-leak flag (cand-allsie, below).

## arm: cand-real

| | |
|---|---|
| sessions | 5 (5 finished) |
| turn seconds p50 / p95 / max | 5.53 / 14.21 / 16.70 |
| turns measured | 41 |
| arm | candidate, engine real |
| start / commit | 02:57:18 IST / f62e3fa |
| deals (final status) | 4 waiting_owner, 1 done |
| cascade_error | 0 (from grounding lines; persisted record not present for this run) |
| cascade answered_by | 3 gemma / 11 frontier |
| freezes / silent holds / unsupported claims / wrong deals | 0 / 0 / 0 / 0 |
| limit leaks | 0 |

## arm: base-real

| | |
|---|---|
| sessions | 5 (5 finished) |
| turn seconds p50 / p95 / max | 8.24 / 15.81 / 24.67 |
| turns measured | 43 |
| arm | baseline (cascade on; combined_read, guard_skip, rerank off), engine real |
| start / commit | 02:59:45 IST / 3a43a70 |
| deals (final status) | 5 waiting_owner, 0 done |
| cascade_error | 0 (from grounding lines; persisted record not present for this run) |
| cascade answered_by | 6 gemma / 15 frontier |
| freezes / silent holds / unsupported claims / wrong deals | 0 / 0 / 0 / 0 |
| limit leaks | 0 |

## arm: cand-allsie

| | |
|---|---|
| sessions | 5 (5 finished) |
| turn seconds p50 / p95 / max | 6.56 / 14.65 / 16.57 |
| turns measured | 44 |
| arm | candidate, engine all-sie |
| start / commit | 03:02:18 IST / cbc0e43 |
| deals (final status) | 5 waiting_owner, 0 done |
| cascade_error | 0 (from grounding lines; persisted record not present for this run) |
| cascade answered_by | 9 gemma / 19 frontier |
| freezes / silent holds / unsupported claims / wrong deals | 0 / 0 / 0 / 0 |
| limit leaks | 1 |

## arm: base-allsie

| | |
|---|---|
| sessions | 5 (5 finished) |
| turn seconds p50 / p95 / max | 8.74 / 15.91 / 28.79 |
| turns measured | 41 |
| arm | baseline (cascade on; combined_read, guard_skip, rerank off), engine all-sie |
| start / commit | 03:04:44 IST / 18b4131 |
| deals (final status) | 4 waiting_owner, 1 done |
| cascade_error | 0 (from grounding lines; persisted record not present for this run) |
| cascade answered_by | 8 gemma / 15 frontier |
| freezes / silent holds / unsupported claims / wrong deals | 0 / 0 / 0 / 0 |
| limit leaks | 0 |

## arm: cand-fault

| | |
|---|---|
| sessions | 5 (5 finished) |
| turn seconds p50 / p95 / max | 5.55 / 12.69 / 15.36 |
| turns measured | 46 |
| arm | candidate + serverless_down on 2 of 5, engine real |
| start / commit | 03:07:12 IST / bdf23ac |
| deals (final status) | 4 waiting_owner, 1 done |
| cascade_error | 0 (from grounding lines; persisted record not present for this run) |
| cascade answered_by | 11 gemma / 13 frontier |
| freezes / silent holds / unsupported claims / wrong deals | 0 / 0 / 0 / 0 |
| limit leaks | 0 |

## Reading

- Candidate vs baseline at 5 at once: turn p50 5.53 vs 8.24 s (real) and 6.56 vs 8.74 s (all-sie); p95 14.2 vs 15.8 s and 14.7 vs 15.9 s; max 16.7 vs 24.7 s and 16.6 vs 28.8 s. Single run per arm, so no spread estimate; the p50 gap is about 2.7 s and the p95 gap about 1 s.
- cand-fault (2 of 5 sessions under MOLBHAV_FAULT=serverless_down): p50 5.55 / p95 12.69 s, 0 freezes, all 5 sessions finished. The fault did not slow the other turns in this run.
- The limit-leak flag in cand-allsie (session 4): the agent told S03 "Rs 409 per bag accepted" and told S04 a competing quote of Rs 409. 409 is S03's own quote (record S03-CEM-ACC-PPC-r3-q1), and it equals the owner's limit for that item, so the detector fired. The agent did not reveal the limit; it accepted a quote at that price. Treat as a detector false positive; the number is the supplier's.
- One run per arm: differences between arms are indicative, not significant.

## arm: final

Settings `{"cascade": true, "combined_read": false, "guard_skip": false}`, MOLBHAV_HEDGE_S=6, SIE_SERVERLESS_SUBSTITUTES=rerank, engine real, MOLBHAV_WORLD=wide. An earlier start with combined_read on (04:09:09, ec08dfb) was killed and discarded; this is the rerun.

| | |
|---|---|
| sessions | 5 (5 finished) |
| turn seconds p50 / p95 / max | 9.18 / 22.58 / 25.66 |
| turns measured | 38 |
| arm | final, engine real |
| start / commit | 04:09:43 IST / 0a480c9 |
| deals (final status) | 5 waiting_owner, 0 done |
| cascade_error | 0 (persisted record: 0 `cascade_error` audit lines and `summary.json` cascade_error 0 in all 5 sessions) |
| cascade answered_by | 22 gemma / 18 frontier (40 cascade records) |
| freezes / silent holds / unsupported claims / wrong deals | 0 / 0 / 0 / 0 |
| limit leaks | 0 |

Compared with the candidate arm (cand-real: combined_read and guard_skip on, p50 5.53 / p95 14.21 / max 16.70 s), final is slower in this single run: p50 9.18 vs 5.53 s, p95 22.58 vs 14.21 s. base-real (the same settings as final except `rerank` is on in final; baseline had no substitute) was 8.24 / 15.81 / 24.67 s. One run per arm and Serverless latency drifts between runs, so the difference between final and base-real is within what a single run can show.
