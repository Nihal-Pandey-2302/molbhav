# FS44: docling under the FH48 drill (2026-12-14 11:49:02-12:21:12 IST, rerun 16/16)

Source: the four live dirs' sie_usage.jsonl under ~/.cache/molbhav/fh48/20261214-114902/, run by
`python -m molbhav.sie.fs44_measure ...` -> results.json here. Logs checked: demo/out/public-drill/2026-12-14-real/run.log.

- 16 uncached docling calls, all Serverless: 8 PDF reads, 8 background evidence prefetches.
- PDF reads: p50 1.69 s; the p95 of 11.84 s is one call, the first read of the first run (11:49:37, cold); the other 7 are 1.52-2.04 s.
- Prefetch: p50 1.25 s, p95/max 4.23 s (two calls at 4.2 s, six at 1.1-1.5 s).
- Overlap: 5 of 8 prefetch calls overlapped a read (any model) in time. Sequence per run shows the prefetch starting right after the PDF read.
- 429/503/scale-out lines in run.log: 0. The usage log does not record errors, so this covers only the one log file given.
- Not measured here: the before (pre-gate) state; no comparable drill log exists, so this is an after-only measurement.
