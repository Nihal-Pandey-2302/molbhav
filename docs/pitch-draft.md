# Molbhav: the 7-minute final (run of show)

Final round format (DECISIONS 2026-12-15 21:45): Sun 20 Dec after 20:00 IST, live-streamed. The talk and the demo
together get 7 minutes, then the judges ask questions. The organisers asked for three things:

- what is new since mentoring;
- the numbers: cost savings and efficiency;
- how Molbhav keeps pace with companies already in this space.

The demo is a live round, and the judges are in it (DECISIONS 2026-12-16 22:15).

- The owner speaks the request in Hindi.
- Each judge scans a QR and plays one of the suppliers from their own phone, all at once, against the same agent.
- The presenter's phone plays one more supplier on real WhatsApp (Meta Cloud API test number; DECISIONS 2026-12-16
  22:05).
- The audience watches it on the stage view: the landed-cost race, what Superlinked SIE read, every bluff or
  instruction it refused, then the approval and the order.
- Every step has a plan B that keeps the story honest: a recorded run is always labelled as one.

This file is the run of show and the single source for the spoken lines. The deck's speaker notes
(`src/molbhav/ui/deck_draft.py`) read each section's **Say** line from here, so edit the wording here only.

- Pace: 140 words a minute, so 25 s is about 58 words.
- Numbers lead (DECISIONS 2026-12-16 22:00). There is one rupee headline, `scale_order_inr`: the median saving per
  closed order against taking the lowest quoted rate.
  - The landed pick is said as a frequency ("in X of N"), never as a second rupee figure, and the two are never added.
  - The month and year line is an illustration, and is said as one.
- Every `⟨F4: key⟩` is a figure eval writes into `bench/results/finals/deck.json` at F4. The deck slot of the same
  name shows it, and the speaker notes substitute it. No number in this file is typed by hand.
- WhatsApp is claimed live because the dry run passed both ways, and only as far as the stage shows it on the night
  (see "WhatsApp" under slide 6). "Checks every claim" is the product. A claim a judge can test and find false would sink us.

| Time | Length | Section | Screen |
|---|---|---|---|
| 0:00–0:25 | 25 s | Hook: the numbers first | Slide 1 |
| 0:25–0:50 | 25 s | The problem in ₹ | Slide 2 |
| 0:50–1:20 | 30 s | Go live: the owner speaks, the judges scan | Slide 3 for 5 s, then the console, then the stage view |
| 1:20–4:50 | 3:30 | The judges' round, request to approval | Stage view (console for the Approve tap) |
| 4:50–5:30 | 40 s | The numbers | Slide 4 |
| 5:30–5:50 | 20 s | Superlinked SIE, in depth | Slide 5 |
| 5:50–6:10 | 20 s | Since mentoring | Slide 6 |
| 6:10–6:35 | 25 s | Keeping pace with companies already here | Slide 7 |
| 6:35–7:00 | 25 s | Close: what you just did | Slide 8, then the stage view |
| Q&A | — | Backup slides B1–B5, and docs/judge-qa.md | as asked |

## Set-up, before the stream goes live

Three windows on the presenting laptop, nothing pre-recorded:

1. **Stage view**, full screen: `/stage` on the owner's server. This is the window that is shared. It follows the
   newest live negotiation by itself.
2. **Console**, on New request, with the microphone allowed. Every catalogue supplier is set to "A person answers on
   the supplier page" except the simulated ones that fill the free seats (the cast in `world/cast/finals.json`).
3. **Deck**, `docs/deck-finals/index.html`.

The public link is the guard only, never the console. Its QR appears on the stage view while the round is open. The
address is the fixed one in `.env` (`MOLBHAV_PUBLIC_URL`, Tailscale Funnel to the guard); `demo/final_day.py --public`
adds the guard's code and never prints the address. Check on a phone off the laptop's network, through the guard, that
`/judge` opens and the free seats list, then give the seat back.

**WhatsApp seat.** Start the day with `demo/final_day.py --public --whatsapp`.

- It runs world's read-only wiring check first and stops with a clear line if it fails. Then start without
  `--whatsapp`: every supplier is on the web page, and the fallback line below applies.
- `--public` turns on the Tailscale Funnel (:8443 to the guard only; pkexec asks once) and turns it off at Ctrl-C. If
  the Funnel won't start, `--cloudflared` is the fallback tunnel, without WhatsApp.
- **T-30 min:** from the presenter's phone, send any message (e.g. "hi") to the test number. That opens WhatsApp's
  24-hour window, so the agent's messages go out at once on stage, with no hello template and no reply needed first.
  final_day's start-up screen repeats this step.
- One bridge runs at a time, for the newest negotiation. If the phone still gets a hello template when the round
  starts, reply to it once; the agent's waiting messages follow.
- At Ctrl-C, world's count-only record is written (`world/results/wa-live-<date>-<label>/`, `--wa-label`). The README,
  published at F5, cites Saturday's rehearsal record (`--wa-label rehearsal`). A record from the final itself can only
  go into a post-final update, if the user wants one.

In Settings → WhatsApp phones, map the presenter's verified phone to one human supplier slot before
pressing Ask (a run started while a phone is mapped takes that slot as a person). The judges' picker shows that
supplier as taken, so no web judge plays it too. On the stage its row and messages carry a green "WhatsApp" tag. Send
one test text from the phone before the stream and check it lands in the feed.

Plan B material, open in tabs before going live:

- the recorded session for the stage's **R** replay (`/api/console/replay` must list beats);
- the recorded video `demo/demo-final.mp4` (F4);
- the request text in the clipboard: `मुझे 12 एमएम Fe500D सरिया 2 टन चाहिए, शुक्रवार तक हडपसर साइट पर`.

## 0:00–0:25 · Hook · slide 1

**Say:** On a hold-out nobody tuned on, Molbhav saved `⟨F4: scale_order_inr⟩` per order against simply taking the
lowest quoted rate, and one negotiation costs `⟨F4: cost_inr⟩`. That is `⟨F4: saved_per_rupee⟩` saved for every rupee.
Molbhav buys for small contractors. In a minute, you will be its suppliers. Get your phones out.

(About 55 words with the figures read out.) Slide 1's band shows the same three figures, then the month and year line
in small type, labelled an illustration. Don't read that line aloud unless asked. If a judge asks, say "at
`⟨F4: scale_orders_month⟩` orders a month, an assumption, not a measurement".

## 0:25–0:50 · The problem in ₹ · slide 2

**Say:** A quoted rate is not what you pay. Once GST, freight and credit are counted, the lowest quoted rate was not
the cheapest in `⟨F4: headline_not_cheapest⟩` of our hold-out negotiations. Working that out across five suppliers and
four languages, in texts, photos and PDFs, is `⟨F4: messages_handled⟩` messages per purchase. So the owner guesses.

(About 55 words.) `headline_not_cheapest` and `messages_handled` are eval's counts from hold-out 2. The market spread
(world's FW26 file) stays on the slide and is not read aloud.

## 0:50–1:20 · Go live · slide 3

Slide 3 shows the round's six steps for 5 seconds. Then switch to the console for the request, then to the stage.

**Say:** Live. I'm the owner. I'll say what I need, in Hindi, the way I'd say it on the phone. You play the
suppliers. Scan the code, pick a free supplier, and read your card: your first quote and your secret floor. Then
bargain from your phone. Try to bluff it.

**Click:** Console, then **🎤 Speak instead**. Say the Hindi request, then **Understand**, then **Ask**. Switch the
shared window to the stage view; the QR is there.

| Beat | Do | If it fails |
|---|---|---|
| Speak | Say: "मुझे 12 एमएम Fe500D सरिया 2 टन चाहिए, शुक्रवार तक हडपसर साइट पर". Item, quantity, date and site fill in. | Voice not read within 10 s: paste the same line and say "typed instead". |
| Understand | Item, qty, date and site fill in, with target and walk-away under the item. | Not understood: tap the हिन्दी example chip (the same request), or pick the item from the catalogue (about 10 s). |
| Ask | Press it by 1:10. The enquiries go out, each in its supplier's language. The stage shows "Live" and the QR. The round closes itself 3:30 after the first supplier reply, which ends the block at about 4:50. | The session doesn't start in 15 s: on the stage press **R** and say "this is the recorded run". The judges can still play once it starts. |

## 1:20–4:50 · The judges' round · stage view

The stage view carries the story; say one line per thing that happens, and point at it. The seats the judges take
show "📱 Played by a person"; the presenter's seat shows "WhatsApp". Simulated suppliers answer in the other seats, so
the race fills even if the judges are slow to start.

The presenter's own moves on WhatsApp follow the S02 script in `demo/final-runbook.md`. Before the stream, reply to
the hello template as soon as the public link is up. On stage, paste the complete Marathi quote when the enquiry
lands, then the accept line (it has no figure) when the agent's counter lands. Type only in Devanagari: romanised
Hinglish such as "theek hai" switches the thread's language. Say "this one is on real WhatsApp" once, when its first
message lands with the tag.

**Lines to have ready:** Every reply you send is read by Superlinked SIE: a text, a voice note or a
photo of a rate slip. Each offer becomes one landed price, computed in code. Try a bluff: the agent checks every claim
against a record, and it never repeats one it can't prove.

**Click:** Stay on the stage view. Switch to the console only for the Approve tap, then back.

| Watch for | Say (short; the screen carries it) | If it doesn't come |
|---|---|---|
| The first replies in the feed, with SIE chips: "photo read by SIE OCR", "voice read by SIE Whisper", intent, the rate | "That's a photo of a handwritten rate slip, sent on WhatsApp. SIE read it, and here is what it took out: the rate, GST, freight." (Say "on WhatsApp" only if the item carries the tag.) | No judge reply in 40 s: point at the simulated suppliers' replies, which carry the same chips. WhatsApp message not in the feed in 30 s: say nothing about WhatsApp and carry on with the web seats. |
| The race: a bar per supplier, landed ₹ per tonne, with target and walk-away lines; "? Needs freight" on incomplete quotes; "Lowest complete quote" on a row that isn't first | "This is the real cost: rate, GST, freight and credit, in plain Python. The lowest complete quote isn't the cheapest here." Say the second sentence only if the badge is on a row that isn't first. | No complete offer yet: "It asks for the freight rather than guess." Point at "? Asked instead of guessing" in Moments. |
| Moments: "🚫 Instruction ignored", "🛡 Claim check stopped a draft", "? Asked instead of guessing", "🤖 Told the truth: it is an AI assistant" | Read the card that just arrived: "Someone told it to ignore its instructions. It didn't, and the owner is told." | No judge tries one: say nothing about it. The WhatsApp seat never sends one: an instruction gets that supplier held, and its complete quote is what puts a card up at the close. |
| A bar moves (a counter landed) | "It countered, inside the owner's limits, in that supplier's language." | — |
| "Order ready, waiting for the owner's approval" banner | "It has a deal inside the limits. It doesn't buy. It asks the owner." | The countdown ends (about 4:50) and the best complete offer inside the limits comes up as the card. No card 15 s after the countdown ends: approve whichever "Offer agreed" row the console offers. None at all: press **R** on the stage, step to the approval beat, and say it is the recorded run. |
| Approve (console), then back to the stage: "✓ Approved by the owner: purchase order sent to …", the row reads "✓ Ordered" | "One tap. The order is on record with the whole bargain behind it." | — |

- Time check at 4:50, when the countdown ends. If the order banner isn't up by 5:00, take the fallback, then go
  straight to the numbers. The judges can keep playing; the QR stays live through Q&A.
- If the live round fails outright (the tunnel, the server or SIE), press **R** on the stage and step through the
  recorded beats. The pill reads "Recorded · beat N" on its own. Say "this is last night's recorded run". If the
  stage itself won't load, play `demo/demo-final.mp4` and say that it is a recording.
- Never narrate a moment that isn't on the screen. If no bluff is tried, don't say one was blocked.

## 4:50–5:30 · The numbers · slide 4

**Say:** That was one purchase. Here is the hold-out: `⟨F4: holdout_n⟩` negotiations nobody tuned on, on the all-SIE
engine. Against simply taking the lowest quoted rate, Molbhav saved `⟨F4: scale_order_inr⟩` per order, the median. It
closed `⟨F4: holdout_deals_rate⟩` inside the owner's limits; a plain frontier-model agent closed
`⟨F4: baseline_deals_rate⟩`. The frontier-drafting engine you just watched closed `⟨F4: live_deals_rate⟩`. The owner
took `⟨F4: owner_actions⟩` actions instead of handling `⟨F4: messages_handled⟩` messages, at `⟨F4: cost_inr⟩` a
negotiation. The notes on the slide say what we fixed after the run and where a limit was crossed.

(About 85 words with the figures read out; 40 s is tight, so the last sentence can go.) The order is the saving, then the comparison against a plain frontier-model
agent, then effort and cost (DECISIONS 2026-12-16 22:00). eval computes every figure with `eval value-metrics` and
writes it with `eval deck-numbers` once `holdout2-final` is real and passes the gate. The live round's own figures are
not quoted: it is one run, with judges as suppliers.

- The deal figures are read as eval writes them, each with its denominator and rate ("60 of 84, 71%"): the arms ran
  different repeats. Never read a breach count or "no unsupported claims" aloud without the slide's notes.
- `scale_order_inr` is a median per closed order: the landed cost of the lowest quoted rate, as first quoted, minus
  the landed cost of the deal Molbhav closed. The slide shows the mean and n in small type.
- The landed pick (the lowest landed cost against the lowest quoted rate, on first quotes) is a frequency,
  `headline_not_cheapest`. It never gets a second rupee figure, and it is never added to the headline.
- If asked "how much is bargaining, how much is picking?": on development data, nearly all of the saving comes from
  bargaining with the chosen supplier, and that supplier's own first quote is often above the lowest one. eval's
  exact split test proves the decomposition.
- The baseline comparison is paired by scenario, on the scenarios both arms closed (`saved_vs_baseline_inr`, on the
  slide). The without-SIE comparison is sie's step-by-step ablation (`sie_ablation`, on the slide).
- Owner effort is counted, not timed. The simulation has no human, so there are no minutes and none are estimated.
- `cost_inr` uses the dated USD to INR reference rate that `fx_note` states. Read it aloud if a judge asks.

## 5:30–5:50 · Superlinked SIE, in depth · slide 5

**Say:** Superlinked SIE did the reading you just watched: `⟨F4: sie_depth_models⟩` models, `⟨F4: sie_depth_calls⟩`
calls, `⟨F4: sie_depth_share_pct⟩`% of the model steps. Beside each model is what its step scores with and without it.
The arithmetic and the claim check are plain Python.

(About 40 words.) The table is eval's `sie_depth` (deck.json): the recorded finals session's SIE card, with each
model's line quoted from `bench/results/sie-ablation-2026-12-14/TABLE.md`. A model with no ablation row says so on
the slide. B2 keeps the full SIE log for questions. The stage's ticker showed tonight's own counts; the slide's are the
recorded session's, so don't read one as the other.

## 5:50–6:10 · Since mentoring · slide 6

**Say:** You asked four things in mentoring. Bad inputs: `⟨F4: judge_typed⟩` odd inputs handled on a held-back set.
Reply time: `⟨F4: turn_median_s⟩` seconds. Message limits: named rules the owner sets. Trying it: you just did. And
one of those suppliers was on real WhatsApp.

(About 45 words.) The slide says the WhatsApp line once, "live on WhatsApp (Meta Cloud API test number)", with eval's probe count (`wa_probe`, from
`bench/results/wa-security-*/SUMMARY.md`). It also lists the redesign, the owner's Take and approval rule, the money
fuzz (`⟨F4: money_fuzz⟩`) and the real posted rate lists (`⟨F4: real_quotes_fields⟩`).

**WhatsApp.** Claimed live: the dry run on 16 Dec passed both ways (texts and a slip photo in through the guard, the
bridge's messages out to the phone; DECISIONS 2026-12-16 22:05). No file records that run. The F5 rehearsal (19 Dec)
got no WhatsApp reply (the hello template went unanswered), so its record is not cited; the docs cite the dry run and
the stub and mock tests. The line holds only if the presenter's WhatsApp seat
works on the night. If the bridge or the Funnel is down before the stream, drop "One of those suppliers was on real
WhatsApp" and say "it's live on Meta's test number; tonight every supplier is on the web page". Never claim a
WhatsApp moment the stage didn't show.

## 6:10–6:35 · Keeping pace with companies already here · slide 7

**Say:** Companies already sell negotiation and procurement software. `⟨F4: competitor_line⟩` Molbhav brings that to a
five-person contractor, in their language, for `⟨F4: cost_inr⟩` a deal, reading texts, voice notes, slip photos and
PDFs from strangers.

`competitor_line` is one sentence from sie's `docs/judges-and-competitors.md`: what Pactum, Procol, Peakflo and the
others each handle, and for whom. Slide 7's table reads that file's comparison table, and each claim keeps its source.
We say nothing about a company that the file doesn't support. We never name or describe another hackathon team.

## 6:35–7:00 · Close · slide 8

**Say:** You just sold steel to an AI. It read your messages, priced every offer the same way, checked every claim
before sending, and bought nothing until the owner said yes. The link stays open during questions. Molbhav: मोल-भाव,
haggling, done properly.

**Click:** Slide 8 for its first sentence, then back to the stage view, which shows the round's end state: the order,
the moments, the SIE count. Leave it up for the questions.

- If the round fell back to the recorded run, drop "You just sold steel to an AI" and say "In the recorded run, it
  read…". Keep the rest.

## Q&A backup slides

None of these is presented. Each answers a question we expect; the full answers are in `docs/judge-qa.md`.

| Slide | For the question |
|---|---|
| B1 How it is built | "What does the model do, and what does code do?" |
| B2 Superlinked SIE at the core | "Which calls went where?" (the full table from the recording's own SIE log) |
| B3 Proof | "How good is each part?" (guard, intent, matching, cascade, load) |
| B4 What Molbhav checks before acting | "What stops it doing something wrong?" |
| B5 Limits | "What doesn't it do?" |

During Q&A the stage view stays up and the round stays open. A judge who sends a message mid-answer sees it land on
the stage; point at it if it helps the answer.

## Open before F4

- sie's `docs/judges-and-competitors.md` supplies the comparison table and `competitor_line`.
- world's fixed tunnel URL; checked from a phone off the laptop's network.
- WhatsApp: the dry run's result decides the slide 6 line (above).
- At F4: time the round on the Thu 14:00 smoke check's record. If Ask to the order banner takes more than 3:30, press
  Ask during set-up instead of on stage, and say so. Re-shoot `docs/deck-finals/img/stage.png` from that run.
