# FS39: phone upload formats (no SIE; format detection and decoding only)

Samples: `~/.cache/molbhav/phone-formats/` (made with ffmpeg and ImageMagick). Probe: `uv run python <probe>` ->
`probe.json` (page rule, `console.save_upload` gate, `junk.sniff`, `junk.screen`, ffprobe duration; 23 files).
Not tested: any model read (needs SIE), and a **real** HEIC (no HEIC encoder here; `synthetic.heic` is a valid ftyp header plus noise).

Three layers: (1) the supplier page (`supplier.html`) converts photos to JPEG in the browser; (2) `console.save_upload` accepts by
**file extension only**; (3) `junk.screen` sniffs the real type before the read.

| Format | Page | Server gate | junk.screen | Verdict |
|---|---|---|---|---|
| JPEG / PNG / WebP screenshot | sent as is (<=2.5 MB) or re-encoded to JPEG at <=2000 px | accepted | passes | accepted |
| iPhone HEIC/HEIF | converted to JPEG by `createImageBitmap` (Safari and iOS Chrome decode HEIC) | `.heic` refused: "photo files must be one of .jpeg, .jpg, .png, .webp" | `refused:type` "an iPhone HEIC photo, which we cannot read" | converted in the browser; refused with a clear message if it reaches the server. Android Chrome cannot decode HEIC: the page falls back and says "photo too large", which is the wrong reason |
| HEIC renamed `.jpg` | n/a | accepted (extension) | refused:type, clear message | refused with a clear message |
| AVIF, GIF, BMP, TIFF | `image/*` picker lets them in; no conversion if the browser cannot decode | refused by extension | refused:type (GIF named; BMP/TIFF "a file we do not recognise") | refused, clear |
| AVIF renamed `.jpg` | n/a | accepted | **was routed to the speech model** (its ftyp box looks like an m4a); now refused as "an AVIF image" | **bug, fixed** (see below) |
| PDF from WhatsApp (image PDF, 1 page) | sent | accepted | passes | accepted (the read itself is untested here) |
| voice: webm/opus (Chrome recorder, file with duration) | sent | accepted | passes, kind=voice | accepted |
| voice: webm/opus **no duration header** (what MediaRecorder streams) | sent | accepted | passes | accepted, but the 2-minute cap is **not applied**: ffprobe gives no duration, so only the 12 MB size limit bounds it |
| voice: m4a/aac (Android file, Safari recorder with fragmented mp4) | sent | accepted | passes | accepted (fragmented mp4: ffprobe does give a duration) |
| voice: WhatsApp `.opus` / `.ogg` | sent | accepted | passes | accepted |
| voice: wav, mp3 | sent | accepted | passes | accepted |
| voice: >150 s file with a duration | sent | refused:too_long with the reason | n/a | refused, clear |
| voice: `.weba`, `.aac`, `.amr`, `.3gp` | page accepts the name then rejects it ("type") | refused by extension | `.weba` passes if it got there (sniff = webm); raw ADTS aac sniffs as "unknown" -> refused | `.weba`, `.3gp` (Android recorders) and `.aac` refused although the audio is decodable |

No format crashed anything. Every refusal carries a reason.

## Fixed now (mine, before the read, `read_version()` unchanged)

- `junk.sniff`: an AVIF/AVIS file was classed as an m4a voice note. Now `avif` (refused with a clear message); more HEIC brands
  recognised (heim, heis, hevx, msf1). Test: `tests/intake/test_junk.py::test_sniff_avif_is_not_a_voice_note`.
  `read_version()` before and after: `auto-002547865781` (the cache fills stay valid).

## Proposals (not mine; none touches the frozen read functions, so none changes `read_version()`)

1. **ship, `console.save_upload`: accept by sniffed type, not by extension.** Call `junk.sniff` on the first 4 KB and accept any voice
   type in `VOICE_TYPES` and any of jpeg/png/webp/pdf whatever the name says; store with the extension of the real type. Fixes
   `.weba`/`.3gp`/mislabelled files. Needs no read_version change: the read cache key already follows the stored file's bytes and
   extension, and nothing in the read functions changes.
2. **ship, `_duration` fallback.** When ffprobe prints no duration (MediaRecorder webm), count it with
   `ffmpeg -i f -f null -` (0.16 s for 160 s of audio here) and apply the 150 s cap. No read_version change.
3. **ship, optional: transcode voice to ogg/opus or wav before storing** (`ffmpeg -i in -c:a libopus out.ogg`). Only worth it if a
   real webm/m4a read on SIE fails; I could not test this without SIE. If done, the stored file differs from the upload, so the
   cache key changes for those uploads only; `read_version()` stays.
4. **ship, HEIC on the server.** ImageMagick here reads HEIC (libheif), so `magick in.heic -auto-orient -resize 2000x2000\> out.jpg`
   would work as a fallback for a HEIC that reaches the server (HEIC named `.jpg`, or sent from a browser that skips the canvas step).
   Untested on a real HEIC. No read_version change (the conversion is before the read).
5. **ship, page text:** when `createImageBitmap` fails on a HEIC (Android Chrome), say "send it as JPEG or take a screenshot" rather
   than `photo_big`.

Open risk: whether SIE's whisper route accepts webm/opus and fragmented m4a bytes. Earlier benches used wav/ogg/mp3, so this needs
one live read of each when SIE is free (about 10 s of audio each, a few credits). I have not run it.
