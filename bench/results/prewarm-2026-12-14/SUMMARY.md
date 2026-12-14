# FS50: first-message latency, cold vs pre-warmed

- cold: n=2, median 24.96 s, max 42.27 s
- warm: n=2, median 32.24 s, max 35.22 s
- pre-warm cost (warm arm), wall s: [15.52, 13.59]

## Median seconds by stage
- guard: cold 15.340000000000002, warm 21.29
- intent: cold 2.3899999999999997, warm 4.234999999999999
- extract: cold 0.9, warm 0.865
- match: cold 2.12, warm 2.84
- gemma: cold 1.23, warm 1.0550000000000002
- draft: cold 2.98, warm 1.955
- total: cold 24.96, warm 32.24

Cold = container restarted, no pre-warm; Serverless replicas as cold as the idle gap left them.
Source: results.json (written by prewarm_measure.py).
