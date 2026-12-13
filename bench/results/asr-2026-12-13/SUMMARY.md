# Speech reading on world/scenarios/media-dev voice fixtures (6 Marathi, 6 Hindi, 4 Hinglish), SIE Serverless

Models served: openai/whisper-large-v3-turbo and nvidia/parakeet-tdt-0.6b-v3 (European languages only; no Hindi or Marathi). The local container has only whisper-large-v3-turbo. There is no Indic ASR to route to.
Variants: auto (live default), fixlang (language = the fixture's language), hi, mr (forced), fix (the auto transcript rewritten by Gemma-4-31B-it). Word recall and numbers found are defined in src/molbhav/sie/asr_eval.py; per-fixture transcripts in results.json.

| fixtures | variant | word recall | numbers found |
|---|---|---|---|
| mr | auto | 0.13 | 1/8 |
| mr | fixlang | 0.15 | 1/8 |
| mr | forced hi | 0.16 | 1/8 |
| mr | forced mr | 0.15 | 1/8 |
| mr | Gemma rewrite | 0.38 | 1/8 |
| hi | auto | 0.22 | 6/8 |
| hi | forced hi | 0.22 | 6/8 |
| hi | Gemma rewrite | 0.46 | 7/8 |
| hinglish | auto | 0.32 | 4/5 |
| hinglish | Gemma rewrite | 0.55 | 4/5 |

Reading: a language hint changes nothing measurable. Marathi number words are lost at the Whisper step (e.g. "एकोणसाठ हजार आठशे" heard as "7,008"), and Gemma's rewrite does not get them back (1/8) and sometimes adds words that were not said ("5 टक्के डिस्काउंट" in X010). The fixtures are synthetic Piper speech at 12 kbps, so real voices may do better or worse.
