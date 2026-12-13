# Simulator readiness for hold-out 2 (FW35), 2026-12-14

Written by world. Sources: `git log` on `src/molbhav/sim`, `world/sim`, `src/molbhav/world/{runtime,cast}.py`; bench/holdout2/RUN-PLAN.md section 4 (what hold-out 2 sets); `src/molbhav/agent/live/plan.py:166-171` (how live sessions build simulators). I did not read any hold-out scenario.

## 1. Do the hold params leak into hold-out 2?

No. `hold_landed` / `hold_rounds` (bbf1452) exist in one place: `CASTS["finals"]["members"]["S01"]["params"]` in `src/molbhav/world/cast.py`.
- No persona in `world/sim/personas.json` has them; neither supplier in the base or the wide hidden data sets them.
- `_step` reads them with `.get`, so a supplier without the key behaves exactly as before.
- A cast is applied only when a live request carries `settings.cast` (plan.py:171) or the process has `MOLBHAV_CAST` set (runtime.py:178). Hold-out 2 runs set neither (RUN-PLAN section 4 sets `MOLBHAV_WORLD=wide` and `MOLBHAV_SIM_WALKAWAY=1` only). Check on eval's side: `MOLBHAV_CAST` must be unset in the h2-run environment.
- Test: `tests/sim/test_cast.py::test_hold_params_exist_only_in_the_finals_cast` (8 passed in that file, ruff clean). It checks every persona, 20+ supplier/sku pairs built without a cast in both worlds, and that the only cast member carrying the params is finals S01.

## 2. Every simulator change since the wide world (12-13 16:39), general or demo-only

"Used by hold-out 2" = reaches a hold-out 2 run as eval's plan sets it up (frozen SHA, wide world, walk-away on, sim backend haiku by default, `persist_dir` always passed).

| Commit | Change | Kind | Hold-out 2 |
|---|---|---|---|
| afca0b5, 3157fbb | wide world (50 items, 10 suppliers); cast prices checked against Pune December rates; two wide-world prices moved | general (data) | yes, the wide world is the hold-out 2 world. Both landed before eval wrote the hold-out 2 scenarios (4b2ada3, 19:14) |
| 67d0faa, f827c2f | live haiku simulator (thinking off), richer replies per kind, voice | general | yes (voice only if a scenario uses it) |
| 9994558, b9c7d8d | finals cast and `MOLBHAV_CAST` | demo-only | no (needs `cast`) |
| a16174b | judge persona cards | demo / judge tooling | no |
| 3186f5d | two-item basket fixtures, per-unit freight answers | dev fixtures | no (own fixtures) |
| 51f9f64 | walk-away (`MOLBHAV_SIM_WALKAWAY=1`), per-persona `walk_after` 3 to 6, `walk_if_below` 0.92 x2 | general, off unless the env is set | yes, set to 1 by the plan (persona patience) |
| 28778b6, 08b1dba | `impatient` and `only:<ids>` walk modes | test modes | no |
| 05319cd | `persist_dir`: a simulator's thread survives a restart | general, behaviour-neutral without a restart | yes (plan.py passes it always) |
| 01dcaa7 | FW31: LLM-voiced replies checked against the hidden terms (GST, freight, unit, credit, advance); regenerate once, then template | general | yes for haiku-voiced replies (changes wording only; price is chosen in code) |
| fac1002 | a model reply may repeat the buyer's own latest counter, never offer a sub-floor price as its own | general | yes |
| 2d58826 | PDF, slip and voice script checked against the hidden terms; ex-godown slips no longer say "freight extra" | general | yes |
| b2b2fd2 | `MOLBHAV_SIM_WALK_DELAY_S` (delay the walk message) | test mode | no |
| a75c644, 09d1e6c, bbf1452 | finals cast: S04 states freight, S09 stays "at actual", S02 Marathi text, S01 slow concession + hold | demo-only (cast) | no |

Older sim changes (12-01 to 12-02: counter parsing, floor invariants, stress and negotiation generators, hold-out seed handling) are before any hold-out 1 or 2 run and are general behaviour.

Two honest caveats for the write-up:
- Hold-out 1 reruns on 12-13/14 straddle some of these (walk-away is on in the F3 strategy run, 02:36, which is after FW31 at 01:14 but the earlier price_band run at 23:06 predates walk-away). Hold-out 1 and hold-out 2 numbers are therefore not from one identical simulator; hold-out 2 is the only set measured end to end on the final one.
- The simulator's price is chosen in code, but haiku wording can differ run to run. A single hold-out 2 arm is one draw; this is a noise source, not a bias.

## 3. Freeze proposal

From freeze 2 (Thu 17 Dec 21:00) until hold-out 2 ends:
- **No edits without the coordinator's OK** to: `src/molbhav/sim/`, `world/sim/*.json`, `src/molbhav/world/runtime.py`, `src/molbhav/world/cast.py`, and the wide-world data (`world/wide/`, `world/*.json`).
- **Allowed:** tests, docs, new files that the sim and live path do not import (judge drivers, reports), and `world/cast/` demo data once the coordinator signs it off, since a cast does not reach hold-out 2.
- **Fingerprint:** at freeze I write `world/results/sim-fingerprint-<sha>.txt` with a sha256 for each file above. Eval records it next to the h2-run SHA, and I re-check it when hold-out 2 ends to show nothing moved. h2-run uses a frozen worktree, so an edit in main would not change results, only make the demo simulator differ from the measured one; the fingerprint catches that.
- A needed fix during the freeze goes through the coordinator as a dated one-line decision naming the change and whether hold-out 2 results before it stay valid.
