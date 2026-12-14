# FE20 dry run, what it showed (hand-written, 2026-12-14)

12 dev media inputs (photo, pdf, voice incl. an mr-hinted one) into scratch dirs `bench/cache/fe20-dry/cache` (live pass) and `cache-local` (local pass, SIE slot 11, 12 jobs, 12 written, 0 failed, voice ~95 s each on CPU). Command and report: `bench/cache/fe20-dry/fill-live-report.json`, `bench/results/read-cache-2026-12-14.json` (local).

- cache_audit and strict probe: live 0 missing / 0 ReadCacheMiss, local 0 / 0 (SUMMARY.md).
- PROVENANCE.md written in both directories; READER_FINGERPRINT.json in both.
- h2-run refusals shown: missing fingerprint (`simulator fingerprint unrecorded`, `no READER_FINGERPRINT.json`), MOLBHAV_CAST set (`refusing to run: MOLBHAV_CAST ...`), resolved settings differing from RUN-PLAN.
- "Overall: NOT COMPLETE" in SUMMARY.md is the freeze gate working: the tree was dirty (10 files under src/ at 20:17), so the reader-freeze line reads NOT OK. At the real fill the tree must be clean at the freeze-2 SHA.
- Fixed earlier in this task: per-mode cache dirs, per-arm export, fingerprint env list and settings gate.
