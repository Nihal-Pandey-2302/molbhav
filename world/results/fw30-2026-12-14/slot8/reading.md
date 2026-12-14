# Paired reading: final vs gskip

## final

| arm folder | turns | p50 | p95 | max |
|---|---|---|---|---|
| final-r2 | 38 | 10.74 | 17.99 | 21.38 |
| final-r3 | 42 | 10.71 | 19.93 | 27.61 |
| **pooled** | 80 | 10.71 | 19.93 | 27.61 |

By path (agent-side turn seconds): gemma n=66 p50 9.73 p95 17.06; after_doubt n=21 p50 11.3 p95 15.34; direct n=1 p50 27.61 p95 27.61

gemma_dropped (field names): {'rate': 1}; text_chars: {'n': 87, 'p50': 229, 'p95': 572, 'max': 934}

## gskip

| arm folder | turns | p50 | p95 | max |
|---|---|---|---|---|
| gskip-r1 | 39 | 13.54 | 30.05 | 31.62 |
| gskip-r2 | 34 | 9.96 | 25.58 | 29.81 |
| **pooled** | 73 | 11.36 | 27.69 | 31.62 |

By path (agent-side turn seconds): gemma n=62 p50 8.46 p95 27.69; after_doubt n=16 p50 14.39 p95 26.9; direct n=1 p50 26.45 p95 26.45

gemma_dropped (field names): {'credit_days': 2}; text_chars: {'n': 78, 'p50': 249, 'p95': 521, 'max': 884}

## Difference gskip minus final (seconds, cluster bootstrap 95% CI, whole sessions resampled with replacement, pooled across runs, 4000 resamples, seed 7)

| | diff | CI low | CI high |
|---|---|---|---|
| p50 | 0.65 | -2.8 | 4.59 |
| p95 | 7.76 | 4.28 | 14.22 |

Percentile method everywhere: the judge driver's, sorted[min(n-1, int(p*n))], so figures match findings.json and SUMMARY.md. With few sessions per side the interval is wide; it is an interval, not a test.
