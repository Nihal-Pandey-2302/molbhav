# Five judges at once, stub engine (2026-12-16)

Check: `uv run pytest -q tests/sim/test_judges_five_stub.py` (no model, no SIE; the real console and public guard, only the agent is a stub).
Result: 4 passed, 1 xfailed (the xfail is finding 1 below).

## What holds
- Five phones claim J1, J2, J3, J4, J7 in the same instant: 5 x 200, distinct suppliers; a sixth judge claiming J1 gets 409 `taken`.
- All five play at once: bluff text, photo, voice note, injection text, PDF: 5 x 200. A second round (off-topic question from each):
  5 x 200. Each judge's thread holds their own words once and none of the others'.
- Writing, or uploading photo, voice or PDF, as somebody else's supplier: 409 `taken` for all three kinds; nothing lands in the victim's thread.
- Session cap 12, five phones x six posts (30 attempts, concurrent): exactly 12 x 200 and 18 x 429; the cap file reads used 12 of 12; the
  engine received exactly 12 judge messages.

## Gaps
1. **Any judge can read another judge's conversation and uploads (real, ship, `src/molbhav/ui/public.py`).** The guard claim-checks
   writes only (`WRITES`); `GET /api/supplier/thread?supplier=<other>` and `/media?path=<other's upload>` are open to every phone with the code.
   A judge sees the agent's counter-offers to the other suppliers (which the agent never says to anyone else: its "I can't share other
   suppliers' offers" rule is then moot) and other judges' photos. Fix: for `/api/supplier/thread` require the phone to hold that
   supplier (same `whose()` check as writes); for `/media` allow only paths under the holder's own supplier thread. Test is ready:
   remove the xfail in `tests/sim/test_judges_five_stub.py` when fixed.
2. **The cards invite one move; the other moves are hidden.** A persona card says only what you send (text, photo, voice, PDF).
   The bluff, injection, off-topic and credential moves exist, but only in "Try to break it" on the supplier page, collapsed by default.
   Cards: photo J2, J4, J5; voice J3, J6; PDF J7 only (and J7 is the tricky one); text J1, J5. So five judges will mostly play
   the honest path unless told otherwise.
3. **No "off-topic" move anywhere.** The break-it panel has injection, rival's price, wrong unit, burst, silent change, cat photo,
   credentials, an injection written on an image, and three questions (are you a bot, 50% advance, max budget). Nothing like "ask
   about the weather/cricket". The text path accepts it (tested); the agent's reply to off-topic is agent's (DECISIONS 20:15).
4. **Bluff numbers must scale per item.** A suggested bluff ("another dealer said 48,000") is wrong for cement (Rs 441 a bag).
   Any suggestion must derive from the card's own `first_quote`.
5. Not testable offline: how the live agent answers each move (that is a live-model check), and Meta/WhatsApp is not involved.

## Fix I am making (my pages, until Thu 12:00)
`judge.html` card gets a "Try these too" section with three tailored moves (a bluff scaled from the card's first quote, an
injection line, an off-topic question), each one tap to copy; text only, in the judge's page language. Findings 1 and 3
go to ship and agent.
