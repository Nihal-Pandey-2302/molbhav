# All-sie judge_bots shakedown, 2026-12-19 15:21 IST (world)

Engine all-sie (MOLBHAV_LAUNCH_ENGINE), fresh live dir, `final_day --public --no-funnel`, `rehearsal_round.py --no-record --stop-usd 0.5`
with bots J1,J3,J4,J7 (J4 stalls). Commit under test: 01f5f8bd-era tree (main at run time). Gemma probe before: 3 passes in a row (first call 30.9 s cold, then 1.5 and 1.1 s).
Files: round.json (driver), messages.json (every message, from run.db), sie_usage.jsonl (every SIE call).

- Spend: llm $0.0009 + SIE $0.0145 = $0.0154 (round.json).
- Gemma: 16 chat calls, slowest 4.6 s, no timeout, no 503. 5 extract-cascade calls fell back to the frontier reader (fallback flag).
- Agent turn times (judge message in -> reply out, audit `timings`): 5.3-17.4 s, median about 8 s; S01 17.4, S03 13.6, S09 11.8 first turns.
- Round: closed on the 150 s timebox (session done, 162.5 s). No order card, no approval (approved: null). 15 rounds, 25 messages.
  Offers: S02 (WhatsApp seat, simulated) walked; S10 held (advance 100% > owner's 30%). Judge suppliers produced no usable quote: S01 61,500/t then 55,000/t without GST status (asked twice, held), S03 voice rate bag cement (unmatched item), S09 PDF unmatched item plus an injection line ignored, S04 stalled by design.
- Replies: held 4 threads; no template-only fallback seen on the first turn. Clarifying asks after the first turn are fixed-form lines ("<item> ke baare mein: ...") even for Marathi S03, which got a Hindi/Devanagari ask on a Marathi supplier's off-topic and "theek hai, done" turns (language mismatch).
