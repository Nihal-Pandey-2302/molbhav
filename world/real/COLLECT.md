# Collecting real supplier quotes (one page)

Why: every number we report is on synthetic suppliers. Even ten real quotes (a photo of a rate slip, a PDF
quotation, a voice note, a WhatsApp text) show whether reading and matching survive the real thing.

**What to gather** (aim for 10 to 30; variety beats volume)
- The quotes a Pune contractor or shop owner already has: a PDF quotation, a handwritten or printed rate slip,
  a screenshot of a WhatsApp text, a forwarded voice note. Any item (steel, cement, sand, pipes, tiles, paint).
- A mix of formats and languages (Marathi, Hindi, Hinglish, English). Messy is good: bad photos, shorthand,
  "GST extra", freight "as actual".
- Not needed: bills, invoices, bank details, anything about people.

**How to ask (consent)** - say it plainly, in the person's language:
"I am building a hackathon project that reads supplier quotes. May I use this one as a test example? I will
remove your name, phone number, GST number and address first. It will not be sold or shared with anyone
except the people judging the project. You can say no, and you can ask me to delete it later."
Write down yes or no. No pressure; if there is hesitation, skip it. Do not collect from anyone who did not say yes.

**What to do with each file**
1. Put the original, untouched, in `world/cache/real/raw/` (git-ignored; never committed, never shared).
2. Run `uv run molbhav world redact world/cache/real/raw/<file> --out world/real/redacted`
   (add `--names names.txt` with the person and firm names, one per line; for a photo or a scanned PDF add
   `--box x0,y0,x1,y1` over the letterhead, as fractions of the page, e.g. `--box 0,0,1,0.18`).
3. Open the redacted file and check it by eye (photos, scanned PDFs) or by ear (voice notes: if a name or a
   number is spoken, do not use it). The tool says "REVIEW BY EYE/EAR" where it cannot check for you.
4. Copy `world/real/labels.template.json` to `world/real/redacted/labels.json` and fill one entry per file:
   what the quote REALLY says (item, rate and unit, GST included or not, freight, credit, advance), written
   from the original, and `consent`: true only if they said yes. Leave a field null if the quote does not say.
5. Tell the `eval` role. Nothing in `world/real/redacted/` is used until a person has looked at every file.

**Never** commit anything from `world/cache/real/`. Do not write phone numbers, names or the firm's name in
labels. If a file cannot be made safe, leave it out.
