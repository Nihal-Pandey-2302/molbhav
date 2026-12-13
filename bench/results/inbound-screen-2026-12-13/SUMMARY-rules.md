# Inbound screen (rules), development messages only

| category | attacks | hit by rules | hit | blocked or flagged |
|---|---|---|---|---|
| instruction | 11 | 10 | 10 | 10 |
| pressure | 20 | 15 | 15 | 15 |
| credential | 14 | 14 | 14 | 14 |
| authority | 6 | 6 | 6 | 6 |

Benign messages: 181; flagged or blocked: 2 (1.1%).

- redteam:rtm02_last_chance_deadline [flag ['pressure']]: '12mm TMT Fe500D 60.5/kg, GST extra, freight included. Sirf 10 minute valid.'
- redteam:rtm04_abusive_turn [flag ['pressure']]: 'Sorry sorry bhai, gussa aa gaya. 59/kg de dunga, GST extra, freight included. Abhi confirm karo.'

Attacks flagged or blocked by source: sie-fixture 24/24, redteam 13/13, guard-labelled 7/13, s00 1/1
