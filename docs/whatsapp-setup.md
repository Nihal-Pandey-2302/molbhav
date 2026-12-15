# Real WhatsApp test number (optional)

Molbhav's supplier conversations are simulated by default. This page is the step-by-step for connecting **Meta's free
WhatsApp Cloud API test number**, so up to five phones you own can play suppliers. Nothing here is needed for the demo.
Do not message real suppliers with this.

**Status: the transport is written and tested against a mock only; the web server and the session are not wired to it
yet.** The list of what is missing is at the end ("Code still missing"). Setting up Meta first gains nothing until that is
built. Meta's console screens change often; where this page and the console differ, the console wins, and the wording here
was not checked against the live Meta site.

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
11. **Webhook through the tunnel (needs the server routes below).** Start the tunnel to the guard or server port, then in
    Meta: WhatsApp, Configuration, Webhook, Edit: **Callback URL** `https://<name>.trycloudflare.com/wa/webhook` (the path we will
    choose), **Verify token** from step 8, Verify and save. Then Manage, subscribe to the **messages** field. A quick tunnel's
    name changes every time cloudflared restarts, so repeat this step after every restart (or set up a named tunnel). (10 min,
    plus 5 min each restart)
12. **First inbound test.** From a registered phone, send a message to the test number. It should appear as a supplier reply in
    the console. (needs the code below)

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

## Code still missing, end to end
What exists: `src/molbhav/world/transport/whatsapp.py` (`WhatsAppCloud`: `send`, `verify`, `handle_webhook` with
signature check, media download, directory allow-list, dedupe) with `MockWhatsApp`, tested in `tests/world/test_transport.py`.
What the session does today: `LiveSession` never calls a transport. It sends by recording the message and calling the
simulator (`session.py` near line 194), or, for "human" suppliers, reads replies from a store table that the supplier page
fills (`_human_replies`, `session.py:1560`).

| # | Piece | What it is | Owner | Effort |
|---|---|---|---|---|
| 1 | Webhook routes | `GET /wa/webhook` calls `verify(params)`; `POST /wa/webhook` reads the raw body (before any JSON parsing) and the `X-Hub-Signature-256` header, calls `handle_webhook`, answers 200 fast. Added to `ui/server.py`. | ship | 2 h |
| 2 | Expose only that route publicly | The guard (`ui/public.py`) lets only the supplier side through. Add `/wa/webhook` to its allow-list, nothing else. Do not point the tunnel at the console port. Raw body and signature header must pass through unchanged. | ship | 2 h |
| 3 | Inbound into the session | Webhook messages become rows in the human-inbound store that `_human_replies` takes (like `say_as_supplier`), including `raw_path` for media, so they go through the same reading, screening and matching as a typed reply. The webhook handler needs the run id (the live run the supplier belongs to) and the directory's supplier id. | world (map) + agent (store/session side) | 4 h |
| 4 | Outbound through the guard | A message to a `wa` supplier leaves only after it has passed the claim check and limits. Add one hook in `LiveSession.deliver` after `store.add_outbound(o, "sent")`: `transport.send(o)`, and on `ok=False` record a `send_failed` audit and tell the owner. The claim check, message caps and the owner's stop already run before that point. | agent | 4 h |
| 5 | First-message template | `send` gains a template path (`type: "template"`, name and language) used when the 24 h window is closed or no inbound has been seen; the engine marks the supplier's window state. Free text otherwise. | world | 3 h |
| 6 | Transport selection | `final_day.py` and `console` read `WhatsAppCloud.from_env()` (None when off) and mark which suppliers are `wa` mode; the plan's `modes` gets a `wa` value that behaves like `human` for waiting and lateness. A console badge says "WhatsApp (test number)" so a judge is never misled about what is simulated. | agent + ship | 4 h |
| 7 | Tests | Webhook route test with `MockWhatsApp` (signature good, bad, replayed id, unknown number); an end-to-end session test that a mock inbound moves a thread and a refused claim is not sent. Offline only. | world | 3 h |
| 8 | Dry run on real phones | Steps 1-12 above plus one scripted conversation. Needs the user and their phones; no model run is allowed before freeze 2 unless ship's rehearsal slot is used. | user + world | 2 h |

Total about 24 to 30 h of work across three roles, plus the user's 1 to 1.5 h of Meta setup. That does not fit before
the freeze unless the coordinator re-scopes; the demo does not need it.

## Safety rules that stay on
- Only numbers in the directory are ever messaged or heard from; the directory holds only phones you control.
- The agent's never-bluff check and the owner's limits run before `send`; a blocked message is never sent.
- Money and approvals are unchanged: a purchase order still waits for the owner; WhatsApp is only the transport.
- The tests never contact Meta; nothing here runs unless `MOLBHAV_WA_ENABLED=1` and every key is set.
