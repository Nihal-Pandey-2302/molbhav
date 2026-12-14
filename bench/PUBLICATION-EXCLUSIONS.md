# One-off dev probes in src/molbhav/eval/

Every script is published. These are single-use measurement or audit scripts, kept so each result under
`bench/results/` can be reproduced; the shared scorers (`score`, `judge`, `leakrule`, `spend`, `infra`, `run`, `h2`,
`holdout2*`, `redteam`, `readme_check`, `f3_gate`) are the code the pipeline depends on.

One-off probes: `codever`, `delivery_scan`, `po_accept_scan`, `evidence`, `intent_measure`, `guard_measure`,
`inbound_measure`, `fa36_heldback`, `fa38_heldback`, `owner_heldback`, `junk_heldback`, `ask_measure`,
`cascade_measure`, `latency`, `answer_card`.
