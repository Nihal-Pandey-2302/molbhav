# FS23: extract / turn latency (dev texts only; all numbers from the results.json files named)

| variant | solo p50/p95 s | 3-at-once p50/p95 s | quality |
|---|---|---|---|
| separate intent+extract calls | 4.32 / 6.83 | 7.95 / 10.52 | fields 89.3%, rates 88.1%, intent 81.9% |
| combined call (`intake/turn_combined.py`) | 3.69 / 5.07 | 7.16 / 9.31 | fields 89.3%, rates 88.1%, intent 87.5% |
(`bench/results/turn-latency-2026-12-13-t1/results.json`; 40 extract texts, 72 labelled intents.)

| cascade reader, real headless frontier | solo p50/p95 s | 3-at-once p50/p95 s | answered |
|---|---|---|---|
| no hedge | 3.77 / 10.14 | 6.16 / 11.43 | gemma 36, frontier 12 |
| hedge at 4 s (`MOLBHAV_HEDGE_S`) | 3.83 / 9.07 | 5.24 / 9.93 | gemma 36, frontier 12, hedged 24 of 48 calls |
(`bench/results/hedge-latency-2026-12-13-t1/results.json`.)

Findings: compact prompt cut solo latency only and dropped rate_unit (not adopted; fields 74.0%); 3-at-once is queueing-bound.
The p95 tail is the frontier escalations (12 of 48 reads fail the trust checks), not slow Gemma: the hedge saves ~1 s p95.
Quality is unchanged by the hedge (same checks decide). Logged model: Gemma id or frontier id, step "cascade".

## Hedge default moved to 6 s (coordinator request)
`bench/results/hedge-latency-2026-12-13-t2/results.json`: hedged 4 of 48 reads (8%); Gemma still won 3 of those, so 3 frontier
reads in 48 (6%) were started and discarded. p95 solo 9.28 s, 3-at-once 9.60 s (no hedge: 10.14 / 11.43; 4 s hedge: 9.07 / 9.93).
Frontier reads that were used: 12 of 48 (trust-check escalations, unchanged). Wasted frontier reads cost per read what a used one
does (headless `claude -p`, ~150-400 output tokens, see frontier_usage_samples in the results file; USD 0 on the CLI backend).
