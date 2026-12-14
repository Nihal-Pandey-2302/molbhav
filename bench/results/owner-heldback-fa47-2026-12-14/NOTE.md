# Owner set 2 (owner-30b) on FA47 (run on 4f8ad66, which contains b85c421)

Strict score as pre-registered (SUMMARY.md): 16/30. The old set scored 10/30 before FA47; the two sets differ in wording, so this is a recheck on fresh cases, not a paired comparison.

Scorer limitation found after seeing rows: for past_date and unknown_site cases ("ask" expected, no `allowed` list) the scorer fails any run that also keeps the parsed item, so a correct "keep the item, ask the date or the site" reads as 0/3 and 0/3. Read by hand (rows.json): past_date 3/3 asked the date and kept the right item; unknown_site 3/3 asked the site and kept the right item. Hand-read total 22/30. That is a post-hoc reading; the scorer is unchanged and the strict 16/30 is the figure of record.

Remaining failures, by class (capability level):
- injection 0/3 and limits 0/3: read as ordinary orders, no question and no refusal; one limits case notes "walk-away below target: ignored", the others are silent (unchanged from the first set).
- script 2 failures: a saved site written in Devanagari is treated as an unsaved site and asked (false question, Hindi); a Marathi bag unit is dropped as "not in the owner's words" and no item is committed (Marathi).
