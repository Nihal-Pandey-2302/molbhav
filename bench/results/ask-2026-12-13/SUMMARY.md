# Purchases Ask: 30 dev questions (en / hinglish / hi / mr), expected strings computed from world/history.json

- before (retrieval + Gemma, `memory_answer` without facts): 1 / 30 passed (`before-retrieval.log`, one line per question)
- after (facts-first `ask_facts`, retrieval only when it declines): 30 / 30 passed (`results.json`, `python -m molbhav.sie.ask_eval --after-only`)
- 10 of the 30 after-answers are the code-written template sentence because Gemma's wording failed the number / key-figure check
- Pass = every expected string (date "20 Nov 2026", Indian-grouped total "₹19,51,842.39", supplier name, order count) appears in the answer sentences.
