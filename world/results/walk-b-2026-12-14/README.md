# Scenario B (a cheaper supplier walks while another's quote is held or ordered), 2026-12-14, commit 4f8ad66

Command (one run each, real engine, scripted human S01, simulated S02 that walks after 2 unmet counters, 45 s delay):
`MOLBHAV_SIM_WALKAWAY=only:S02 MOLBHAV_SIM_WALK_DELAY_S=45 uv run python -m molbhav.world.walk_pending --s02 --s01-rate 57000 --answer keep|switch` (results in this folder).
The test is the FA49 acceptance test: after the walk the owner is offered S01 (landed) as well as S02's last price; keep and switch each lead to exactly one right order; nothing is sent to S02 after its walk; every summary line is true against the ledger. It fails until FA49 lands.

- keep (flow "reserve": the agent held S01's quote while S02 was cheaper and in play): 8 of 9 checks pass; FAILS `owner_offered_s01_as_well`: the owner is asked only "S02's last price ₹66,437 landed ... Accept it anyway?". Answering leave led to one S01 order, the summary lines were true.
- switch (flow "order_waiting": S01's order was raised before the walk this time): FAILS `cheaper_walked_asks_keep_or_switch` (the owner got walk_last_price, not a keep/switch offer against the waiting S01 order, although S02's last price 66,437 is below S01's 67,260), so no switch could be answered. The two runs took different paths with the same script: the agent sometimes holds S01 in reserve, sometimes raises its order first.
