# Live round: time until a judge's read is visible, N at once

Mock, no SIE calls. Latencies are drawn from the measured read calls in `bench/sie_usage.jsonl` (counts in `results.json`). Mix: half photos, 40% voice, 10% PDF; every judge sends at the same instant (worst case). `serverless` = live mode (parallel); `local` = what the same reads would meet on the local container's exclusive one-at-a-time lock (seconds until the read is visible, queue included). Excludes the agent's extract/match/draft after the read. Limit: the Serverless samples come from mostly one-at-a-time calls, so five at once is not modelled as slower; the text-turn concurrency run (`bench/results/sie-concurrency-2026-12-13/SUMMARY.md`) saw p90 rise by a third at five sessions and no errors.

| judges at once | path | reads | p50 s | p95 s | max s |
|---|---|---|---|---|---|
| 1 | serverless | 2000 | 2.31 | 9.92 | 136.5 |
| 1 | local | 2000 | 39.32 | 563.56 | 977.8 |
| 3 | serverless | 6000 | 2.16 | 8.47 | 136.5 |
| 3 | local | 6000 | 95.59 | 977.8 | 2104.9 |
| 5 | serverless | 10000 | 2.17 | 9.31 | 136.5 |
| 5 | local | 10000 | 156.33 | 1112.05 | 3377.4 |

What this means: in live mode the local queue never holds a read; `check_routing()` (run at final start) names any condition that would put reads on it (live mode off, no key, Serverless stop reached). The Serverless tail is what remains: cold replicas and capacity retries.
