# SIE under 1, 3 and 5 concurrent live sessions

Live mode, 8 back-to-back turns per session (worst case). Seconds.

| sessions | step | n | p50 | p90 | max |
|---|---|---|---|---|---|
| 1 | intent | 8 | 0.992 | 1.024 | 1.02 |
| 1 | guard | 8 | 0.932 | 1.077 | 1.08 |
| 1 | embed | 8 | 0.824 | 0.888 | 0.89 |
| 1 | extract | 8 | 0.43 | 0.496 | 0.5 |
| 1 | rerank | 8 | 0.442 | 0.489 | 0.49 |
| 3 | intent | 24 | 1.083 | 1.138 | 1.24 |
| 3 | guard | 24 | 1.108 | 1.201 | 1.21 |
| 3 | embed | 24 | 0.861 | 0.929 | 0.96 |
| 3 | extract | 24 | 0.488 | 0.644 | 0.72 |
| 3 | rerank | 24 | 0.489 | 0.571 | 0.62 |
| 5 | intent | 40 | 1.053 | 1.395 | 1.45 |
| 5 | guard | 40 | 1.057 | 1.331 | 1.63 |
| 5 | embed | 40 | 0.9 | 1.173 | 1.98 |
| 5 | extract | 40 | 0.482 | 0.68 | 0.72 |
| 5 | rerank | 40 | 0.484 | 0.629 | 0.95 |

- 1 sessions: wall 29.1 s, turn p50/p90 3.591/3.808 s, errors 0 {}, HTTP {'http_200': 16}
- 3 sessions: wall 33.0 s, turn p50/p90 4.214/4.98 s, errors 0 {}, HTTP {'http_200': 48}
- 5 sessions: wall 34.9 s, turn p50/p90 4.127/5.487 s, errors 0 {}, HTTP {'http_200': 80}
- max lock wait on local calls: 0.008 s over 2 local calls
