# Brief check

Every requirement in the Infer-a-Thon brief (Track 1 and the rules for all entries), where this repository meets
it, and what is still open. Checked on 2026-12-14 against the README, the licence, the demo instructions and the
tree that the public copy is built from (the local tree minus the build's private coordination folders).

**Status:** **met** means the requirement is satisfied in this tree. **open** means part of it is still to be done,
and the last column says by whom and when.

## Rules for every entry

| The brief asks for | Where | Status |
|---|---|---|
| Use SIE | [SIE models and where they are used](RESULTS.md#sie-models-and-where-they-are-used); every call goes through [`src/molbhav/sie/client.py`](../src/molbhav/sie/client.py) | met |
| README starts with four lines: Workflow, Input, Action, Proof | The first four lines under the title of [`README.md`](../README.md) | met |
| Public repository | `github.com/Nihal-Pandey-2302/molbhav` is public. Its last push was the round-1 build (2026-12-05) | open: the finals build is published by the user with the publish script after freeze 2 |
| Apache 2.0 or MIT licence | [`LICENSE`](../LICENSE) (Apache 2.0); GitHub detects it as Apache-2.0 | met |
| The line "Superlinked has permission to republish this project as an example." | Right under the links at the top of [`README.md`](../README.md), word for word | met |
| Superlinked may reuse the code, the demo and the showcase | Code under Apache 2.0; video on YouTube and in [`demo/demo-final.mp4`](../demo/demo-final.mp4); replay site and deck public | met for round 1; the finals video and deck are re-shot in F4 |

## Track 1: the agent must

| The brief asks for | Where | Status |
|---|---|---|
| Use SIE | As above | met |
| Read at least three input formats and two languages | Text, voice notes, photos and PDFs in Hindi, Marathi, Hinglish and English: [`src/molbhav/intake/read.py`](../src/molbhav/intake/read.py); each message's `kind`, `lang` and `read_by` in a run's `transcript.jsonl` | met |
| Pull out structured records with typed fields | `QuoteLine` in [`src/molbhav/contracts.py`](../src/molbhav/contracts.py), with the source span of each field | met |
| Match messy names, show the confidence, say so when there is no match | [`src/molbhav/match/match.py`](../src/molbhav/match/match.py): score and margin on every match, no item when unclear; the console shows both | met |
| Decide from rules and history, and explain why | [`src/molbhav/policy/rules.py`](../src/molbhav/policy/rules.py); reasons and rule ids in each run's `decisions.jsonl` | met |
| Reply in the other person's language | Drafts in the supplier's language: [`src/molbhav/negotiate/draft.py`](../src/molbhav/negotiate/draft.py); the supplier page's fixed strings in English, Hindi, Marathi and Hinglish | met |
| A guard model checks every message before it goes out | [`src/molbhav/sie/guard.py`](../src/molbhav/sie/guard.py); [`tests/negotiate/test_gate.py`](../tests/negotiate/test_gate.py) | met |
| Anything that commits money waits for a person | The purchase order waits on the owner's Approve; [`tests/ui/test_gate_e2e.py`](../tests/ui/test_gate_e2e.py) | met |
| Produce structured JSON along with the messages | `po.json` and `run.json` in every run folder | met |

## Track 1: the demo must show

| The brief asks for | Where | Status |
|---|---|---|
| Five cases across three input formats and two languages | [Demo](RESULTS.md#demo): five recorded runs in the replay and the video | met (round-1 recording; the finals recording is F4) |
| One messy reference matched correctly | Demo 1: "12 sutta saria" matched to the TMT bar | met |
| One unclear case where the agent asks instead of guessing | Demo 2 (Marathi voice note) and demo 3 (misread rate slip) | met |
| One case it holds back because of a rule | Demo 4: a stranger asks for a full advance | met |
| The final output and messages | Each run folder's `transcript.jsonl` and `po.json`; the owner's screen in the replay | met |
| Name the closest product and what the agent handles that it doesn't | Pactum: [Prior art](../README.md#prior-art), [`prior-art.md`](prior-art.md) | met |

## Track 1: also in the brief

| The brief says | Where | Status |
|---|---|---|
| A finished transaction, or one ready for a person to approve, without anyone retyping anything | [Results, brief table](RESULTS.md#how-this-meets-the-track-1-brief), row "A transaction ready to approve, without anyone retyping anything" (added after round 1) | met |
| Mock APIs and synthetic data are fine; hooking it up to something real counts in your favour | README brief table, row "Hooked up to something real" (added after round 1): real SIE calls, real Hindi and Marathi speech, a person plays a supplier from a phone. WhatsApp is not connected, on purpose: no message goes to a real number | met, with WhatsApp stated as simulated |
| How to run it | [Run it](../README.md#run-it), [Reproduce](REPRODUCE.md), and (added after round 1) [Run the finals build live](REPRODUCE.md#run-the-finals-build-live) | met |
| "Shows you it got it right" | [Headline result](RESULTS.md#headline-result-held-out-negotiations) and the finals table; every figure traced to a file under `bench/results/` | met for round 1 and the finals component sets; the second hold-out is run after the freeze (eval) |

## Open items outside the README

| Item | Owner | When |
|---|---|---|
| Publish the finals build to the public repository with the publish script | the user | after freeze 2 |
| Finals video, deck heroes and narration from the one post-freeze demo run | ship | F4 |
| Second hold-out results and the post-freeze README figures (round-trip, stress, purchase-order acceptance) | eval, then ship | after freeze 2 |
| Seven published files cite coordination-folder paths that the public copy does not contain (`bench/holdout2/RUN-PLAN.md`, `bench/results/post-freeze-plan.md`, `bench/results/latency-2026-12-13/SUMMARY.md`, `bench/results/sie-ablation-2026-12-14/TABLE.md`, `bench/results/strategy-v2-f3-2026-12-14/SUMMARY.md`, `src/molbhav/eval/f3_gate.py`, `src/molbhav/sie/ablation.py`). They are citations in text, not links, so nothing breaks; a reader can't follow them | eval and sie | optional |
