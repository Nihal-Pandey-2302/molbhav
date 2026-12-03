# Clean-clone check, final (eval, 2026-12-03 night)

Fresh `git clone` of main at 6bffe5f into bench/cache/, no live demo (per coord).

| step | command | exit | result |
|---|---|---|---|
| install | `uv sync --all-groups` | 0 | ok |
| tests | `uv run pytest -q` | 1 | 418 passed, 1 skipped, **1 failed**: tests/world/test_audio_licences.py::test_every_tracked_audio_file_listed_with_known_licence (docs/site/media/final-demo2-L17.ogg, final-demo2-S03-CEM-ULTRATECH-PPC-r3.ogg, final-demo2-S03-CEM-ULTRATECH-PPC-r5.ogg have no licence entry). Fails identically on main. |
| README blocks | `uv run molbhav ui readme --check` | 0 | current, all inputs committed |
| README figures | `uv run molbhav eval readme-check` (on main) | 1 | 52 matched, 252 in generated blocks, 0 unmatched; exit 1 only because 6 lines name superseded runs, all labelled as replaced |
| cached reads | strict read of hx1df6251c-004-S03.ogg (hinted mr), demo3 photo L15.jpg, demo2 D2-S10.pdf via molbhav.intake.read | 0 | all three served from the committed cache (sie_whisper, sie_ocr, sie_docling), no SIE call |
| static replay | `uv run molbhav ui export --out <tmp>` | 0 | five final demos written (index.html, data/, media/, 268 KB) |
| docs paths | grep `/home`, absolute src/href/url(/...), fetch("/...") in docs/index.html, docs/site, the export | - | none found; every relative ref resolves; no remote URLs |
Clone and temp files removed.
