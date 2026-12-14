# FH54: every screen and state to restyle

Checklist for step 2. Whichever direction the user picks, every row is restyled and then shot at 1440 and 390 into
`demo/out/ui-review/2026-12-17/`, from fixture DBs only. Names in `code` are `demo/review_states.py` state names
(the shots); rows without one are reached by a fixture or scratch script named in the row.

Shared foundation, done first:

- Tokens: the `:root` block of `src/molbhav/ui/static/molbhav.css` (8d67af40) gets the new palette, type, space, radius,
  elevation and motion. The token names stay the same: `--green` means ok, `--saffron` ask, `--red` stop, `--indigo` SIE
  and `--wait` neutral. Pages use tokens only.
- Fonts: `.woff2` files go in `src/molbhav/ui/static/fonts/`, with their OFL text, and are loaded with
  `url("fonts/…")`. `assets.py` serves them through the console server and the public guard, with no code needed;
  `export.py` copies them to the static site. Tests: `tests/ui/test_assets.py`.
- Components: buttons, chips (icon plus word), the approval hero card, the offer comparison chart, the formula view,
  the drawer, the inline-SVG icon set, and motion (`prefers-reduced-motion` turns it off).
- Keep FH52 accessibility: 44 px targets at 390, focus kept across re-renders, the `#sr` live region and AA
  contrast. Re-run `demo/review_states.py --a11y F` at the end.

## Owner console (`/console`)

| Group | States |
|---|---|
| Request | `request-empty`, `request-parsed`, `request-basket`, `request-ask-item`, `request-ask-item-cast` |
| Loading / warming | first paint before `CFG` loads; the warming band from FH51 (`/api/public/warm`) |
| Negotiating | `running`, `neg-live`, `neg-live-flagged` (injection flagged), `neg-working`, `neg-working-elsewhere`, `neg-limits` |
| Comparison | the offer chart: landed cost per unit against the target; pending suppliers ("asked freight"); the band strip (rate against the usual range) |
| Ask the owner | `walk-question`, `walk-thread`, `walk-accepted`, `walk-left`, `notyet`, `theysaid`, `needby`, `past`, `yes` |
| Approval | `neg-hold` (the hero card), `neg-approved`, `neg-switch`, `neg-switch-done`, the FA58 confirm ("₹X isn't in any quote we have", scratch `fa58_shot.py`) |
| Changes | `fh42-change`, `fh42-change-refused`, `fh42-changes`, `fh42-limit-offer`, `fh42-addressed`, `fh42-cancelled` |
| Stopped / blocked | `neg-done-withdrawn`, `neg-done-stopped-thread`, stopped by a limit (scratch `fh50_shot.py`), a guard-blocked draft |
| Degraded | `neg-error`; the FH50 outage boxes; the "back" line; "offers read on a backup"; the lost-contact frozen state; the Serverless stop line (SIE_STOP_USD) |
| Basket | `neg-basket`, `neg-basket-item2`, the basket_partial notice, the missing-item state (`missing_shot.py`) |
| Replay | `replay-live-before`, `replay-on`, `replay-step-approval`, `replay-back`, and the exported static replay (`molbhav ui export`) |
| Drawers | `drawer-formula` (gets the new formula view), `drawer-why`, `drawer-sie-summary`, `drawer-evidence-voice`, `drawer-evidence-photo`, `drawer-evidence-confusable`, `drawer-inspect-media`, `drawer-inspect-text`, `drawer-inspect-ours` |
| SIE card | `siecard-none`, `siecard-error`, the live SIE activity list |
| Other pages | `purchases`, `settings`, `settings-never-filled`, `settings-never-open`, `settings-never-error`, `readme-hero` |

## Judge and supplier (through the public guard)

| Group | States |
|---|---|
| Judge | `judge-pick`, waiting for a run, warming band, persona claimed, the QR / link card |
| Try card (`/try`) | the judge's 60-second card |
| Supplier phone | `supplier-phone`, `supplier-working`, `supplier-breakit` (the 8 "Try to break it" items); in English, Hindi, Marathi and Hinglish; voice recording and upload; reading-down, slow and offline states |
| Guard state pages | `STATES` / `state_page` in `public.py`: no_code, expired, slow, cap, upstream_down, ended, waiting; plus the JSON refusals the pages show (too_big, not_here, claim_first, no_run) |

## Also

- Legacy `index.html` at `/`: dark round-1 page. Redirect it to `/console` or restyle it; this is decided at step 2.
- Deck and README heroes take their shots from the restyled console at F4. No re-shoots before freeze 2.
