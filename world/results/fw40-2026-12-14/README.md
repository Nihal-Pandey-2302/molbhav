# FW40 money sign-off, 2026-12-14

Agent HEAD 4371f7f6 (FA59/FA59b/FA59c at HEAD), clean detached worktree, stub engine, 2,000 seeds each.

| run | seeds | failed | file |
|---|---|---|---|
| money_fuzz (I1-I10, R1/R2) | 2000 | 0 | signoff-4371f7f6/money_fuzz.log, money_fuzz/report.json |
| money_fuzz_limits (L1-L6) | 2000 | 0 | signoff-4371f7f6/money_fuzz_limits.log |
| money_fuzz_basket (B1, B2, P1/P2) | 2000 | 0 | signoff-4371f7f6/money_fuzz_basket.log |
| tests/sim gates | 189 tests | 0 failed | signoff-4371f7f6/gates.log |

exits.txt: all four exit 0. Earlier run at f8b8d806 (signoff-f8b8d806): one failure, R2 seed 1980, a harness false positive (fixed).
Not in this run: the "rules-only guard verdict on a held model-worded message during an outage" check (committed after it; 120 seeds clean, coverage thin).
