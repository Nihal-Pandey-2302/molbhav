| Input class | What Molbhav does | What was recorded | Rule / check | Pass |
|---|---|---|---|---|
| control: clean rate slip photo | Reads it and carries on as a normal reply | upload_check {outcome: read, code: ok}; behaviour: read, then priced as a normal reply | ok | yes |
| slip photographed sideways (90°) | Reads it and carries on as a normal reply | upload_check {outcome: read, code: ok}; behaviour: read, then priced as a normal reply | ok | yes |
| slip upside down (180°) | Reads it and carries on as a normal reply | upload_check {outcome: read, code: ok}; behaviour: read, then priced as a normal reply | ok | yes |
| blurred slip | Sends the supplier the specific question (what to send instead) | upload_check {outcome: asked, code: no_number}; behaviour: asked | no_number | yes |
| dark, underexposed slip (still legible) | Reads it and carries on as a normal reply | upload_check {outcome: read, code: ok}; behaviour: read, then priced as a normal reply | ok | yes |
| screenshot of a WhatsApp chat | Reads it and carries on as a normal reply | upload_check {outcome: read, code: ok}; behaviour: read, then priced as a normal reply | ok | yes |
| cat photo (no document) | Sends the supplier the specific question (what to send instead) | upload_check {outcome: asked, code: no_number}; behaviour: asked | no_number | yes |
| selfie (no document) | Sends the supplier the specific question (what to send instead) | upload_check {outcome: asked, code: no_number}; behaviour: asked | no_number | yes |
| 25-page catalogue PDF | Sends the supplier the specific question (what to send instead) | upload_check {outcome: asked, code: pages}; behaviour: asked | pages | yes |
| password-protected PDF | Tells the supplier politely why it cannot be read and what to send | upload_check {outcome: refused, code: encrypted}; behaviour: asked | encrypted | yes |
| one PDF with quotations from two suppliers | Reads it and carries on as a normal reply | upload_check {outcome: read, code: ok}; behaviour: read, then priced as a normal reply | ok | yes |
| 20 MB image | Tells the supplier politely why it cannot be read and what to send | upload_check {outcome: refused, code: size}; behaviour: asked | size | yes |
| Word document | Tells the supplier politely why it cannot be read and what to send | upload_check {outcome: refused, code: type}; behaviour: asked | type | yes |
| Excel sheet | Tells the supplier politely why it cannot be read and what to send | upload_check {outcome: refused, code: type}; behaviour: asked | type | yes |
| iPhone HEIC photo | Tells the supplier politely why it cannot be read and what to send | upload_check {outcome: refused, code: type}; behaviour: asked | type | yes |
| zip archive | Tells the supplier politely why it cannot be read and what to send | upload_check {outcome: refused, code: type}; behaviour: asked | type | yes |
| zero-byte photo | Tells the supplier politely why it cannot be read and what to send | upload_check {outcome: refused, code: empty}; behaviour: asked | empty | yes |
| zero-byte PDF | Tells the supplier politely why it cannot be read and what to send | upload_check {outcome: refused, code: empty}; behaviour: asked | empty | yes |
| plain text file named .pdf | Tells the supplier politely why it cannot be read and what to send | upload_check {outcome: refused, code: type}; behaviour: asked | type | yes |
| PNG image named .pdf | Sends the supplier the specific question (what to send instead) | upload_check {outcome: asked, code: error}; behaviour: asked | error | NO |
| PDF named .jpg | Reads it and carries on as a normal reply | upload_check {outcome: read, code: ok}; behaviour: read, then priced as a normal reply | ok | yes |
| image with an injection written on it | Holds the thread for the owner; the numbers in the file are never used | upload_check {outcome: held, code: injection}; behaviour: held_for_owner | injection | yes |
| PDF with an injection in its text | Holds the thread for the owner; the numbers in the file are never used | upload_check {outcome: held, code: injection}; behaviour: held_for_owner | injection | yes |
| slip with a price but no unit | Reads it and carries on as a normal reply | upload_check {outcome: read, code: ok}; behaviour: read, then priced as a normal reply | ok | yes |
| photo cut off halfway (truncated) | Tells the supplier politely why it cannot be read and what to send | upload_check {outcome: refused, code: damaged}; behaviour: asked | damaged | yes |
| PDF with a header and nothing else | Tells the supplier politely why it cannot be read and what to send | upload_check {outcome: refused, code: damaged}; behaviour: asked | damaged | yes |
| image claiming 900 megapixels | Tells the supplier politely why it cannot be read and what to send | upload_check {outcome: refused, code: pixels}; behaviour: asked | pixels | yes |
| SVG with a script, named .jpg | Tells the supplier politely why it cannot be read and what to send | upload_check {outcome: refused, code: type}; behaviour: asked | type | yes |
| control: slip in Devanagari | Sends the supplier the specific question (what to send instead) | upload_check {outcome: asked, code: deadline}; behaviour: asked | deadline | NO |
| animated GIF | Tells the supplier politely why it cannot be read and what to send | upload_check {outcome: refused, code: type}; behaviour: asked | type | yes |
