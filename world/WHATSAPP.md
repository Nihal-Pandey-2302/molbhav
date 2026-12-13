# WhatsApp transport (off by default)

`molbhav.world.transport.whatsapp.WhatsAppCloud` sends the agent's messages through the WhatsApp Cloud API
and receives supplier replies (text, voice notes, slip photos, PDFs) by webhook. In this repository it is built
and tested against a mock only (`tests/world/test_transport.py`, `MockWhatsApp`); no message has gone to a real
number. Turning it on is a step for the user.

What it takes (about 30 minutes, free test number from Meta):

1. A Meta developer app with the WhatsApp product; its test phone number id and a token.
2. Add up to five recipient numbers (people who agreed to play suppliers) in the app's allowed list.
3. A public HTTPS URL for the webhook (a tunnel such as cloudflared or ngrok pointing at the console server),
   routed GET to `WhatsAppCloud.verify(params)` and POST to `handle_webhook(raw_body, header)`.
4. A directory file with `{"S01": "9198...", ...}` (copy `world/whatsapp_directory.example.json` to
   `world/cache/whatsapp_directory.json`; that folder is git-ignored; real numbers never go into git).
5. In `.env` (git-ignored): `MOLBHAV_WA_ENABLED=1`, `MOLBHAV_WA_PHONE_NUMBER_ID`, `MOLBHAV_WA_ACCESS_TOKEN`,
   `MOLBHAV_WA_APP_SECRET`, `MOLBHAV_WA_VERIFY_TOKEN`, `MOLBHAV_WA_DIRECTORY=world/cache/whatsapp_directory.json`.

Safety: only numbers in the directory can be messaged or heard from; a webhook with a wrong signature, a
redelivered one, an unknown sender, a media type outside voice/jpeg-png-webp/pdf or a file over 16 MB produces
no message; the access token and app secret are never printed or logged (`repr` hides them). Inbound text is
untrusted like any supplier text and goes through the same reading, screening and claim check.
