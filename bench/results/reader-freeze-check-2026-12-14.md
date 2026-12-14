# Reader freeze check, 2026-12-14 (sie, for eval's h2 fill and freeze 2)

Check at the h2 fill: `uv run python -c "from molbhav.intake.read import read_version as r; print(r())"` must print
`auto-002547865781`. Anything else means a covered file or value changed since today's fills (the dev read cache
`bench/cache/reads` is keyed by it; a different version is a cache miss, i.e. new paid reads).
Also: `git status --short src/molbhav/intake/read.py src/molbhav/sie/serverless.py` must be empty and
`git log --oneline -1 -- src/molbhav/intake/read.py` must be 293b87d.

## What `read_version()` covers (src/molbhav/intake/read.py:86)
sha256, first 12 hex, of:
- the source text of 8 functions in `src/molbhav/intake/read.py`: `read_ex`, `ocr_pages`, `render_pages`, `_ocr_entity_text`,
  `plain_text`, `read_variant`, `_photo_on_serverless`, `_pdf_page_ocr`;
- the values: `WHISPER` (openai/whisper-large-v3-turbo), `PADDLE`, `DOCLING`, `MIN_PDF_TEXT_CHARS`, `WHISPER_LANGS`, `_WHISPER_LANG`;
- `sie.serverless.SAME[m]` and `SUBSTITUTE[m]` for those three models (the route maps; the model ids behind `ocr`, `rerank`
  and the like are NOT in it).

## What it does NOT cover (a change here does not change the key, but can change what a read returns)
- the rest of read.py: `_whisper_conf`, `flag_numbers` (flags, not text), `_prefetch_evidence`, `read_batch`, `_cache_get/put`;
- `SIE_SERVERLESS_SUBSTITUTES` (env) and `route()` in serverless.py: `route()` decides which models are used on the live route;
  its 54aecea change today only keeps `ocr` on in live mode;
- `intake/voice_prep.py` (re-encodes odd containers before a read; FS39), `intake/lang.py` (`detect`), SIE container/model weights.

## Today's commits (2026-12-14), by area
Read path (covered files):
- 293b87d `intake/read.py`: derived read version (introduced `auto-...`; it is the version in force; no later edit to read.py).
- `sie/serverless.py` (route maps and routing; the SAME/SUBSTITUTE maps are covered by the hash, route() is not):
  54aecea route() keeps `ocr` in live mode (maps untouched, version unchanged: asserted by its test);
  af39f66 FS20 `rerank` substitute = Qwen3-Reranker-4B (not one of the three read models, so no effect on the version);
  329eeb7, 6983c18 spend/budget bookkeeping (no routing change).
Not read path (intake, after the read; cannot change a cached read's text, only what is made of it):
- extraction/cascade: ba10191 (Gemma year), 81fe982 (zero words), 82e80d5 (`zero_supported`), 88167ab/9ab8738/27eaeff/60e6c9d (competing quotes),
  26794fc (rules: declined figure), c923ba2 + 05ac3ee (extract.py: brand must be catalogue, Whisper cue spellings), af03d28 (offline fallback study);
- junk: fcd0878, 55e15b6, 15d99f4, e04352e (avif sniff);
- cache tooling: 0782128, ebf3563, 89587d2, 8f0a793 `fill_cache`/audit (mode-aware per FS40);
- prefetch: b9896cb (evidence prefetch single flight; reads nothing new, not covered);
- voice_prep: e1b86d6 (FS39) - NOT covered by the hash, see above; it re-encodes only odd containers (no-duration webm and the like); I did not check which cached dev audio goes through it;
- new/study files: voice_numbers.py, whisper_hints.py, competing text (ff01453).

Verdict: nothing committed today changes the covered set after 293b87d; the read freeze holds.
