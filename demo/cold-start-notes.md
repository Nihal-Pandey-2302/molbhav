# A judge's first minute, cold (FH23)

How it was checked: `uv run python demo/cold_start.py --mode phone` and `--mode laptop` play a judge who has never
seen Molbhav, at reading pace, from the link to their first message sent. The phone run starts from the /try card
on the shared screen. The session is rehearsal 10 cut back to the moment the enquiries went out, so the judge finds
what they would find on the day: three suppliers asked, no replies yet. Output, local only:
`demo/out/cold-start-2026-12-14/{phone,laptop}/` holds `cold-start.mp4`, `stills/`, `steps.json` and `captions.srt`.

Timings come from each run's steps.json. The phone run took 61 s from the /try card to the owner screen; the
laptop run took 50 s from opening the link to the first message sent.

## Hesitations found, and what changed

| # | Where | Hesitation | Fix |
|---|---|---|---|
| 1 | Owner screen, after the judge sends | The judge's message did not appear on the shared screen until the agent's turn ended. Step 4 of the /try card says "watch the owner's screen" and nothing arrived. | The console thread shows a person's reply as soon as it is sent: "Just arrived · the agent reads it next", then "being read now" while the turn runs (FH22 steps under it). From `console.arrivals()`. |
| 2 | Judge's phone, while the agent reads | The judge's own photo or text vanished from their chat for the whole turn: it had left the queue but was not stored yet. | Kept on the phone, marked "✓ Received · being read now" (FH22). |
| 3 | Picker | Three suppliers and no hint about what a tap does, or which one is easy for a first try. | One line under the heading: "Tap one. You get a card with your prices, then you chat with the buyer's agent." The first plain-text supplier is marked "Easiest to start: you just type". "Sends:" became "Usually sends:". |
| 4 | Card | No line saying what to do next; the floor said "on the same GST basis". | Above the button: "Next: answer the agent's message with your first quote. It replies within seconds." The floor now says "before GST" or "GST included", like the quote. |
| 5 | Card, photo/voice/PDF personas | A judge who has no handwritten slip at hand stalls. | "Nothing like that at hand? Type it instead; the agent reads text too." |
| 6 | Chat | Once in the chat, the card (first quote, floor) can't be reopened. | The role banner links back: "Your card: first quote and secret floor →". |
| 7 | Chat, after sending | "the agent will read it on its next turn" is system talk. | "✓ Sent · waiting for the agent to read it". |
| 8 | /try card, step 1 | Said the phone opens "the supplier page"; it opens the picker. | "Your phone opens Molbhav in the browser. Nothing to install." |
| 9 | Owner screen, fresh session | A thread nobody has answered showed the raw status "• enquired". | "⏳ Waiting", the same word as its card. |

## Open

- A judge on a laptop sees only the supplier side; the owner side is on the shared screen. A link to the console
  from the judge's page would hand them Approve and Stop, because the console has no read-only mode. Not added.
  A watch-only console view would need a server-side check, not just hidden buttons.
- Not covered by this check: the agent's first answer. The run is staged and no agent runs, so the first message
  stays "sent". The answer time is in the rehearsal timings (demo/final-runbook.md).
