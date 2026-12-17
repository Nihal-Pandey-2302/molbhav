# FS50: first-message latency, cold vs pre-warmed

- cold: n=2, median 21.835 s, max 34.87 s
- warm: n=2, median 11.765 s, max 12.07 s
- pre-warm cost (warm arm), wall s: [33.98, 32.85]

## Median seconds by stage
- guard: cold 12.395, warm 2.705
- intent: cold 2.0599999999999996, warm 3.1100000000000003
- extract: cold 1.12, warm 1.42
- match: cold 2.3, warm 1.81
- gemma: cold 1.0750000000000002, warm 1.05
- draft: cold 2.885, warm 1.67
- total: cold 21.835, warm 11.765

Cold = container restarted, no pre-warm; Serverless replicas as cold as the idle gap left them.
Source: results.json (written by prewarm_measure.py).
