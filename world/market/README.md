# Public price points (Pune and Mumbai, TMT and cement)

`price_points.json` (rebuild: `uv run python -m molbhav.world.build_market`; API: `molbhav.world.market`). 24 rows read from public
pages on 2026-12-13, each with its date, place, unit, low/high, GST basis, scope (trade, retail, dealer-to-retail, mill), kind
(price, trend, forecast), source and URL. For sie's fair-price band as a market reference, not as a quote.

What is in it: Tata nexarc Pune and Mumbai TMT pages (3 Dec 2026): 12 mm Fe500D by brand per kg (x1000 to per tonne, labelled),
the Pune trade band Rs 54,400-55,500/t and retail band Rs 55-64/kg, the Mumbai trade level Rs 57,000-58,500/t, primary rebar
Rs 62,500/t on 27 Nov, the note that the early-November mill-list hike did not hold and a BigMint forecast of December list cuts
of Rs 1,000-2,000/t; InfraLens Pune and Mumbai cement (UltraTech PPC and OPC 53, ACC F2R, Ambuja Compocem) and Pune TMT, 29 Nov 2026.

Limits, plainly: no archived earlier snapshots were available (the Internet Archive had none for these pages in Jun, Aug or Oct
2026), so this is one month of dated statements plus two snippet-only earlier points (`read_in_full: false`, excluded by default);
Tata nexarc rates exclude GST and freight ("GST + freight additional"), InfraLens does not state its GST basis (`not_stated`: our
base world treats cement prices as GST-included); InfraLens brand rows are "inferred from brand premium" by the site; InfraLens'
Mumbai steel page returned HTTP 403; all rows are rounded aggregates, not quotes. Do not mix scopes in one band without saying so.

## Dispersion (FW26)
`dispersion-2026-12.json` (rebuild: `uv run python -m molbhav.world.build_dispersion`): min/median/max/spread for 12 mm Fe500D TMT and OPC 53 cement across
public pages in Pune, Nashik and Mumbai, 29 Nov to 13 Dec 2026, each point with URL, date and the page's own words, plus the landed-cost example
(stress-01-gst-trap) where the lowest headline rate is not the cheapest landed. Sites whose robots.txt names Claude/Anthropic agents (civilinfo.net,
indiamart.com) are not used. Midpoints of the pages' bands; no GST normalisation, so the spread mixes bases (each point lists its own).
