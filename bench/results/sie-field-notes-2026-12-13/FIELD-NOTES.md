# Field notes: Superlinked SIE on Indian-language inputs (2026-12-13)

Molbhav reads Hindi, Marathi, Hinglish and English supplier messages (text, voice notes, photos of slips, PDFs). These notes say what each SIE model did on our development inputs, locally (CPU container) and on SIE Serverless. Every number is read by `molbhav.sie.field_notes` from the file named beside it. Inputs are synthetic (Piper voices, rendered slips and PDFs) unless marked real; the set is small, so treat each number as a measurement on our set.

## openai/whisper-large-v3-turbo (voice notes)

- Real read speech (Google FLEURS, language hint, `bench/results/speech-check-2026-12-02/speech.json`): word error 37.9% in Hindi (15 clips, 10 distinct sentences), 74.8% in Marathi (15 clips, 5 distinct sentences). Small numbers survive (Hindi 17/19 recalled, Marathi 14/15); quote-size numbers are untested on real speech.
- Our 16 synthetic voice notes (`bench/results/serverless-quality-2026-12-13/results.json`): 36 of 47 gold numbers read on Serverless, 36 of 47 locally; mean word error 0.62 Serverless, 0.62 local. Same model, same readings. Marathi words are often misspelt (a sensible reading of 'चारशे वीस' comes back as 'चाशे वीस'); we parse such number words tolerantly and flag them for confirmation.
- Language hint (`bench/results/mr-hint-2026-12-02.json`): passing `language=mr` for Marathi suppliers lowered mean word error from 1.095 to 0.826 on four Marathi notes and 1 of those 4 unhinted readings came out in Gujarati script; numbers were still wrong (0/4 notes with all numbers right). Without the hint whisper auto-detected Marathi as Hindi.
- Owner's spoken request (`bench/results/owner-voice-2026-12-13/results.json`): numbers read [2.0, 12.0, 55000.0] in Hindi, [2.0, 12.0] in Marathi (missing [55000.0]), [2.0, 12.0, 55000.0] in English; 2.31 to 2.98 s per request on Serverless.
- Gaps: no per-segment confidence or language field comes back, so a misheard number cannot be flagged by the model; we flag every number from voice and ask for it in writing.

## Reading photos of slips and scanned PDFs (PaddleOCR-VL-1.5, LightOnOCR-3-4B, GLM-OCR, docling)

- On 15 labelled slip photos (`bench/results/serverless-quality-2026-12-13/results.json`): lightonai/LightOnOCR-3-4B: 39 of 45 numbers, similarity 0.87; local PaddleOCR-VL: 29 of 45 numbers, similarity 0.86; zai-org/GLM-OCR: 31 of 45 numbers, similarity 0.85. LightOnOCR-3-4B is on Serverless and read the most numbers; PaddleOCR-VL runs locally only.
- PaddleOCR-VL-1.5 on short Devanagari slips sometimes continues with invented text after reading the first words (`bench/results/sie-smoke-2026-12-01/smoke-run1.json`); docling's OCR profile keeps Latin text and digits but garbles Devanagari words on scanned PDFs (image-only PDFs were the largest single source of missed fields in our intake breakdown). Born-digital PDF tables are read cleanly by docling.
- Latency on this laptop (`bench/results/sie-latency-2026-12-13/results.json`, host load about 8 to 13, so pessimistic): PaddleOCR-VL 76.95 s warm, docling 5.66 s warm, against about 2 s each on Serverless (`bench/results/serverless-probe-2026-12-13/results.json`).

## fastino/gliner2-large-v1 and other GLiNER models (field extraction)

- Gold quote fields found by an entity of the right label (`bench/results/ner-compare-2026-12-01/ner.json`): gliner2-large-v1: English 7/7, Hinglish 11/22, Hindi 0/5, Marathi 0/4; gliner_multi-v2.1: English 3/7, Hinglish 7/22, Hindi 0/5, Marathi 0/4; gliner-bi-large-v2.0: English 4/7, Hinglish 8/22, Hindi 0/5, Marathi 0/4. On Devanagari text the three models return no entities (or fragments of words): their word splitting breaks Devanagari words. On Latin text and digits they work.
- So Molbhav extracts fields with rules first (catalogue aliases, number words, units, terms) and uses GLiNER2 only on mostly-Latin text as a second opinion. Our suggestion for the model: a Devanagari-aware tokeniser or a multilingual GLiNER2 would remove the largest gap in our pipeline.

## BAAI/bge-m3 and the rerankers (item matching across scripts)

- Matching a supplier's item name (any script, any spelling) to the 29-item catalogue, with bge-m3 retrieval, bge-reranker-v2-m3 and rule checks on grade, size, brand and category: 87% top-1, 13% ask, 0% wrong on 61 mentions (`match-2026-12-02/SUMMARY.md`). Cross-script retrieval works well; the reranker alone cannot separate near-identical catalogue names (Fe500D, Fe500, Fe550D score the same, about 0.73), which is what the attribute checks fix.
- Serverless substitute Qwen3-Reranker-0.6B in place of bge-reranker-v2-m3 (`match-2026-12-13/SUMMARY.md`): 79% top-1, 21% ask, 0% wrong on 61 mentions; we keep bge-reranker-v2-m3 local. bge-m3 itself is on Serverless and gives the same vectors.
- Warm latency locally: bge-m3 0.19 s for one text, reranker 0.59 s for eight candidates (`bench/results/sie-latency-2026-12-13/results.json`). A batch of 40 short texts once pushed the local container to 11 GB, so our client sends batches of 16.

## knowledgator/gliclass-multilang-ultra and relatives (intent, guard, inbound screen)

- Reply intent on 72 labelled replies in four languages (`bench/results/intent-2026-12-02.json`): gliclass-multilang-ultra 62/72 (a rule supplies thread state to separate a counter-offer from a quote), gliclass-multilang-edge 36/72, gliclass-instruct-large 36/72, a frontier model on text alone 67/72. The edge model predicted one class for most inputs.
- As an outgoing-message guard on 46 near-miss messages (`bench/results/guard-world-gliclass-multilang-ultra-2026-12-02.json`): 29/30 legitimate messages passed, 7/11 bad messages blocked where the text alone decides; veiled threats were not caught, and an invented competitor quote cannot be judged from text (that needs a record, which our claim check supplies).
- Serverless Qwen3Guard-Gen-4B on the same 46 (`bench/results/serverless-quality-2026-12-13/results.json`): 25/30 passed, 7/11 blocked; it wrongly blocked 5 legitimate messages, so we keep the local guard.
- Cost model: the prompt holds every label description plus the message, so label length drives latency on CPU: our label descriptions make the prompt several times longer than a short message. Loading it took the container from 5.3 to 10.73 GB (`bench/results/sie-smoke-2026-12-01/loadtest-admission.json`), the largest of the light set. gliclass-multilang is not on Serverless; gliclass-instruct-large is.

## The platform: local CPU container and SIE Serverless

- Serverless answered 7 of 7 models we routed (`bench/results/serverless-probe-2026-12-13/results.json`), calls in 0.31 to 2.09 s; the whole probe cost $0.0043 (one credit is $0.00001). It lists 55 models. Not on Serverless: PaddleOCR-VL, bge-reranker-v2-m3, gliclass-multilang-ultra and -edge, Qwen3Guard-Gen-0.6B.
- On a 12-thread laptop with no GPU the local container loads whisper in 99.5 s and answers in 69.93 s per short voice note (`bench/results/sie-latency-2026-12-13/results.json`); Serverless answers in about 2 s. Models cannot be unloaded individually through the API, so we restart the container to free memory; its memory monitor reads the host's RAM rather than the container limit, which on our laptop meant eviction either never happened or happened constantly depending on the threshold.
- With the server's memory-pressure threshold set low, its monitor (which compares the host's RAM, not the container limit) made 110 evictions in one afternoon and killed 81 requests in flight (`bench/results/sie-eviction-2026-12-02.md`). We now check the container's memory ourselves before each load.
- SIE-first extraction (rules plus checks, frontier model only on failure; `bench/results/cascade-*/results.json`): SIE alone handled 31 of 69 development inputs.

## What we would ask of SIE

- Devanagari-aware tokenisation in GLiNER2 and GLiNER models (our largest extraction gap).
- gliclass-multilang on Serverless, and an unload call plus container-aware memory limits for the local CPU image.
- A language field and a confidence value in whisper's result.
