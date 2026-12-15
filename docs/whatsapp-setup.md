# Real WhatsApp test number (optional)

Molbhav's supplier conversations are simulated by default. This page is the step-by-step for connecting **Meta's free
WhatsApp Cloud API test number**, so up to five phones you own can play suppliers. Nothing here is needed for the demo.
Do not message real suppliers with this.

**Status: built and tested offline against a mock Meta (`tests/world/test_wa_bridge.py`, `tests/ui/test_wa_webhook.py`);
never run against Meta yet.** The session is unchanged: WhatsApp is one more client of the same store the supplier phone page
uses. Off unless `MOLBHAV_WA_ENABLED=1`. Meta's console screens change often; where this page and the console differ, the console
wins (the Meta steps were not checked against the live site).

## What you need
- A personal Facebook account, and one to five phones with WhatsApp (yours or people who agree to take part).
- `cloudflared` (already used for the judges' link, see `demo/final-runbook.md`).
- A **Business portfolio** (Meta Business Suite) for the permanent token; creating one is free and needs no documents for a
  test-number app.

## Steps (about 60 to 90 minutes the first time; allow a day if Meta asks to verify your account)
1. **Developer account.** Go to developers.facebook.com, log in, accept the developer terms, verify a phone number or email.
   (10 min)
2. **Create the app.** My Apps, Create App, use case "Other" / type **Business**. Give it a name. Attach your Business
   portfolio when asked. (10 min)
3. **Add WhatsApp.** In the app dashboard, Add product, **WhatsApp**, Set up. Meta creates a test WhatsApp Business account
   and a **free test number** and shows its **Phone number ID** and WhatsApp Business Account ID. (5 min)
4. **Add recipients (max 5).** On WhatsApp, API Setup, "To", Manage phone number list: add each phone in international form
   (`+91…`). Each phone gets a code on WhatsApp to confirm. Only these phones can receive messages from the test number. (5
   min per phone)
5. **Send Meta's own test message** from the API Setup page (the `hello_world` template) to check the phone receives it. This
   is a click in Meta's console, not our code. (5 min)
6. **Permanent token.** The token on API Setup lasts 24 hours; do not use it. Business settings, Users, **System users**, Add,
   role Admin. Assign the app (full control) and the WhatsApp account. Generate token, choose the app, permissions
   `whatsapp_business_messaging` and `whatsapp_business_management`, expiry **Never**. Copy it once. (15 min)
7. **App secret.** App settings, Basic, App secret, Show. (2 min)
8. **Verify token.** You make this one up: any long random string, e.g. `openssl rand -hex 24`. Meta sends it back during the
   webhook handshake and we compare. (1 min)
9. **Directory file.** A JSON file outside the repo, e.g. `~/.config/molbhav/wa-directory.json`:
   `{"S01": "91XXXXXXXXXX", "S02": "91YYYYYYYYYY"}` (supplier id to number, digits only). Only these numbers can be messaged or
   heard from; everything else is ignored. Never commit it.
10. **Set `.env`** (names only here; values go in your own `.env`, never in git or chat):
    - `MOLBHAV_WA_ENABLED=1`
    - `MOLBHAV_WA_PHONE_NUMBER_ID`
    - `MOLBHAV_WA_ACCESS_TOKEN` (the system-user token)
    - `MOLBHAV_WA_APP_SECRET`
    - `MOLBHAV_WA_VERIFY_TOKEN`
    - `MOLBHAV_WA_DIRECTORY` (path of the file in step 9)
    - optional: `MOLBHAV_WA_API_VERSION` (default `v21.0`), `MOLBHAV_WA_MEDIA_DIR` (where inbound voice notes, photos and PDFs
      are saved)
11. **Webhook through the tunnel.** The webhook is `/wa/webhook` on the console server, and the public guard (port **8780**)
    lets that one path through without a judge code. Point the tunnel at the **guard, port 8780**, never at the console port 8765:
    start the guard (`uv run molbhav ui public --follow --upstream 8765 --port 8780`, or `final_day.py --public`), then
    `cloudflared tunnel --no-autoupdate --url http://127.0.0.1:8780`. In Meta: WhatsApp, Configuration, Webhook, Edit:
    **Callback URL** `https://<name>.trycloudflare.com/wa/webhook`, **Verify token** from step 8, Verify and save, then subscribe
    to the **messages** field. A quick tunnel's name changes every time cloudflared restarts, so repeat this step after every
    restart (or use a named tunnel). (10 min, plus 5 min each restart)
12. **Choose the phone supplier.** In the storyboard the phone supplier is **S02** (`demo/final-runbook.md`, "New request":
    set S02 to "A person answers on the supplier page"). Put S02 in the directory file from step 9 with your WhatsApp number.
    The run must start with that supplier as a person; the directory alone does not select it.

## How to run it
1. `.env` has the keys from step 10 and the directory file maps `S02`. Start the console as usual (`final_day.py`, or
   `uv run molbhav ui serve`), plus the guard and tunnel from step 11. The console shows a "WhatsApp on" badge when configured.
2. Start the run from the console with S02 as a person.
3. In a second terminal, start the bridge for that run: `uv run molbhav wa-bridge --run <run id>` (the run id is in the console
   URL, `?run=...`). It prints what it sent. Ctrl-C stops it; start it again any time, nothing is sent twice.
4. What the bridge does: it sends only messages the engine has really sent (after the claim check, the message caps and the owner's
   stop); never a held accept or a blocked draft. If the phone has not written in the last 24 hours it sends one `hello_world`
   template and holds the text. Reply to it from the phone and the held messages follow within about 3 seconds.
5. What comes back: text, voice notes, photos and PDFs from the phone arrive at `/wa/webhook`, are checked like an upload on the
   phone page, and go to the same place a typed reply goes. Anything from a number outside the directory is ignored.
6. To stop everything: Ctrl-C the bridge, kill the tunnel (`kill <PID>`), remove `MOLBHAV_WA_ENABLED` from `.env`.

## Limits that matter on the day
- **Recipients must be pre-registered** (step 4), at most **5**. Anything else fails at Meta. We also refuse any number not in
  the directory.
- **24-hour window.** Free-form text can be sent to a phone only within 24 h of that phone's last message to the test number.
  Outside the window, only an approved **template** works. The test number only has `hello_world` unless you create more
  (template approval is usually quick, not instant).
- **The first message needs a template.** Our enquiry is free text, so for a phone that has not written first, the first
  outbound has to be a template (e.g. `hello_world`), or the phone must send "hi" first. The transport sends free text only
  today; template support is item 5 below.
- **Rate and number limits.** The test number is for development: a small daily cap on distinct recipients and a lower
  throughput than a production number. Fine for five phones.
- **Voice notes and photos** come in as media ids that must be downloaded within a short time with the token (built, mock-tested).
- Meta redelivers webhooks; the transport dedupes by message id. Webhooks must be answered within seconds with HTTP 200.
- The token and app secret are keys: keep them in `.env` only. If one leaks, rotate it in Meta.

## Adding phones during the day (owner panel)
The owner's local panel (console only, never through the tunnel or the guard) adds or removes a phone and a name; each goes to the
first free slot of S02, S03, S05, S06, S07 (`MOLBHAV_WA_SLOTS` changes the list), at most 5 in all. The bridge and the webhook
pick the change up by themselves. Before a phone is added here, Meta must have it: in Meta's console add the number to the
recipient list and the person reads you the code WhatsApp sends them. Unregistered phones cannot be answered (error 131030).
A slot only plays if its supplier is a person in the run: use "add supplier" as a person. If a slot changes hands, what waited
for the old person is dropped and the new person starts with a template. Judges' own phones stay on the web page.

## The 20-minute version (keys already in `.env`)
Commands for the session running it (`world/wa_dryrun.sh`, `MOLBHAV_WA_ENABLED=1` only on the processes it starts, `.env` untouched):
`up` (seeds, starts console and guard, about 10 s) → `tunnel` (prints the callback URL) → you paste it in Meta → `bridge` (the
first thing that sends: one `hello_world` template to your phone) → your phone actions → `show` → `down` (stops only its own pids,
deletes `/tmp/wa-dry`). `up` already checks locally, without Meta, that the handshake answers 200 for the right verify token, 403
for a wrong one, and 403 for an unsigned POST, and that other paths through the guard are 404.

**Your part, about 15 minutes:**
1. (3 min) Meta console, WhatsApp, Configuration, Webhook: Callback URL = the printed URL, Verify token = yours from `.env`; Verify and
   save; subscribe to **messages**. Tell the session "verified".
2. (1 min) Your phone gets the `hello_world` template. Reply `haan bolo`. Within seconds two messages follow (enquiry, then a rate question).
3. (2 min) Reply with text: `12 mm ka rate 59 rupaye kilo, GST alag`.
4. (2 min) Send a **voice note** (5 seconds, any words).
5. (2 min) Send a **photo** (a handwritten line, or anything), then a PDF if you have one.
6. (1 min) Say "done". The session runs `show`, then `down`; then rotate nothing (keys never left `.env`).
Expected: 4 to 6 reply rows (text, text, voice, photo, optional pdf) and matching files under `uploads/`; no duplicate on your phone after a
bridge restart (the session restarts it once).

## Dry run (about 1.5 hours, after the keys are in `.env`; no model, no SIE)
Uses a throwaway folder and two scripted messages, so nothing is negotiated and no model is called. Do it in this order and stop
at the first thing that fails; `uv run python world/wa_dryrun.py show` prints what has arrived at any point.

1. (10 min) `export MOLBHAV_LIVE_DIR=/tmp/wa-dry`, then `uv run python world/wa_dryrun.py seed S02`. It creates the run
   `live-wa-dry` with S02 as a person and two scripted messages marked sent.
2. (10 min) In that same shell, start the console on that folder (`uv run molbhav ui serve`, port 8765) and the guard
   (`uv run molbhav ui public --follow --upstream 8765 --port 8780`). Start the tunnel to 8780 and enter the callback in Meta
   (step 11). Check Meta says the webhook verified. If it does not: the verify token differs, the tunnel points at the wrong
   port, or `MOLBHAV_WA_ENABLED` is not 1.
3. (5 min) Start the bridge in another shell with the same `MOLBHAV_LIVE_DIR`: `uv run molbhav wa-bridge --run live-wa-dry`.
   Expected: your phone gets the **hello_world template** (not the enquiry, because you have not written in the last 24 h) and
   the bridge prints `templates 1`. `wa_dryrun.py show` lists `routes` for S02.
4. (5 min) From your phone, send the text `haan, bolo`. Expected within seconds: `show` lists a reply row (kind text), and the
   bridge sends the enquiry and then the second message to your phone, in order, once each.
5. (10 min) Reply with a line such as `12 mm ka rate 59 rupaye kilo, GST alag`. Expected: another reply row. Stop and restart the
   bridge: nothing is resent.
6. (10 min) Send a **voice note** (a few seconds, any words). Expected: a row of kind voice, a file under
   `/tmp/wa-dry/live-wa-dry/uploads/`, `show` lists it. This dry run does **not** read it (that needs the SIE and is paid for
   in the real run); it proves the audio arrived and passed the checks.
7. (10 min) Send a **photo** (a handwritten line is ideal). Expected: a row of kind photo and a file in uploads/. A PDF the same way.
8. (10 min) Send a message from a **second, unregistered** phone if you have one: expected nothing in `show` (ignored). Send a
   12 MB+ file or a `.exe`: expected a text row like `[pdf could not be fetched: ...]` or `[... could not be used: ...]`.
9. (5 min) Try to break the idempotence: kill the bridge with Ctrl-C mid-run, restart it, `show`'s bridge lines must not change,
   and your phone must not get a duplicate.
10. (10 min) Tear down: Ctrl-C bridge, console and guard; `kill` the tunnel PID; `rm -rf /tmp/wa-dry`; unset
    `MOLBHAV_WA_ENABLED`. Rotate the Meta token if you pasted it anywhere by mistake.

A real negotiation over WhatsApp (S02 as a person in a live run) is the same as step 3-5 but with the engine's own messages; it
uses the SIE and the models like any live run, so it counts against the day's budget and the freeze rules.

## Safety rules that stay on
- Only numbers in the directory are ever messaged or heard from; the directory holds only phones you control.
- The agent's never-bluff check and the owner's limits run before `send`; a blocked message is never sent.
- Money and approvals are unchanged: a purchase order still waits for the owner; WhatsApp is only the transport.
- The tests never contact Meta; nothing here runs unless `MOLBHAV_WA_ENABLED=1` and every key is set.
