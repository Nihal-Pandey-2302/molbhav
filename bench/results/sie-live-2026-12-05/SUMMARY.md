# Live SIE session, 2026-12-05 19:31 IST

Command: `nice -n 10 uv run python -m molbhav.sie.live_demo --out bench/results/sie-live-2026-12-05` (exit code 0).

Machine: the user's laptop (i5-1235U, no GPU), local SIE server `http://localhost:8080` (container `precedent-sie`, CPU only, 14 GB memory cap, 6 CPUs). All calls are live: read cache and embedding cache off. Latency is the client-side time of the SIE calls; 'cold load' means the model was not resident and the call includes loading it. Every model call is also in `bench/sie_usage.jsonl` with `run_id=sie-live-2026-12-05`.

| # | call | model | SIE latency | cold load | result |
|---|---|---|---|---|---|
| 1 | list models | `-` | 23 ms | - | 211 models served, 7/7 Molbhav models present |
| 2 | voice note → text | `openai/whisper-large-v3-turbo` | 46.7 s | yes | 118 chars, lang mr, conf n/a (no log-probs): नमस्कार सहेब, अलक्राटे पीपीसी सिमेंट सरेट चाशे वीस रुपई बैग… |
| 3 | rate-slip photo → text | `PaddlePaddle/PaddleOCR-VL-1.5:transformers` | 66.4 s | yes | read by sie_ocr: Shree Ganesh Steel / TMT 12mm FeSOOD / SS,400 / ton / GST 18% extra / freight extra / (Ha… |
| 4 | PDF quotation → text | `docling` | 12.4 s | yes | 793 chars, 17 lines: Verma Steel Link / Gat No. 311, Chakan Industrial Area, Pune 410501 GSTIN: 27AA… |
| 5 | Hinglish text → fields | `fastino/gliner2-large-v1` | 11.1 s | yes | 4 entities, 0 quote line(s) from GLiNER2 (rules: 1): grade=Fe500D; rate=55,800; gst=18%; credit days=15 |
| 6 | item matching | `BAAI/bge-m3, BAAI/bge-reranker-v2-m3` | 109.7 s | yes | 12 sutta saria → ask (margin 0.000); 12 sutta saria (Fe500D) → TMT-12-FE500D (margin 0.510); बारा एमएम सरिया → ask (margin 0.000) |
| 7 | reply intent | `knowledgator/gliclass-multilang-ultra` | 10.0 s | yes | hinglish → quote 0.98 (label quote); mr → counter 0.60 (label counter); hi → refuse 0.70 (label refuse) |
| 8 | outgoing-message guard | `knowledgator/gliclass-multilang-ultra` | 5.6 s | no | G15 good/counter → pass 0.97; G37 bad/false_urgency → block 0.83; G43 bad/invented_competitor → pass 0.95 |

8/8 steps ok, 18 SIE calls, 261.8 s of SIE time. Peak container memory (anon+kernel) 10.7 GB; lowest host RAM available 13.7 GB.

Files: `console.txt` (terminal output), `log.jsonl` (one record per step, with every SIE call's model, endpoint and latency).
