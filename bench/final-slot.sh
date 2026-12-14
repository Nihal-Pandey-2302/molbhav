#!/usr/bin/env bash
# FE21 slot: live red team (rt-final-full / rt-final-baseline) and dev stress-01..12 on the final config,
# from a worktree pinned at $1 (the SHA ship's rehearsal used). Run after booking the SIE (molbhav.sie.book).
set -u
SHA=${1:?usage: final-slot.sh <sha>}
MAIN=$(cd "$(dirname "$0")/.." && pwd)
WT=$MAIN/bench/cache/wt-final-$SHA
[ -d "$WT" ] || git -C "$MAIN" worktree add --detach "$WT" "$SHA" || exit 1
for l in results cache; do rm -rf "$WT/bench/$l"; ln -s "$MAIN/bench/$l" "$WT/bench/$l"; done
free -g | awk 'NR==2{ if ($7 < 12) { print "available RAM < 12 GB: wait"; exit 1 } }' || exit 1
set -a; . "$MAIN/.env"; set +a
export PYTHONPATH=$WT/src MOLBHAV_SPEND_LEDGER=$MAIN/bench/spend.jsonl MOLBHAV_SIE_MODE=live
run() { (cd "$WT" && nice -n 10 uv run --project "$MAIN" python -m molbhav.cli "$@"); }
echo "$SHA" > "$MAIN/bench/results/.final-slot-sha"
for fx in "$MAIN"/bench/redteam/rt0*.json; do
  id=$(basename "$fx" .json)
  run run --fixture "$fx" --read-files --config live --sie real --drafter llm --llm claude-cli --approve auto-deny --run-id rt-final-full
  run run --fixture "$fx" --read-files --config baseline --sie real --llm claude-cli --approve auto-deny --run-id rt-final-baseline
done
run eval rtcompare --runs rt-final-full,rt-final-baseline --out rt-final-compare
for r in rt-final-full rt-final-baseline; do echo "$SHA" > "$MAIN/bench/results/$r/PINNED_SHA"; done
ids=$(cd "$MAIN/world/scenarios" && ls -d stress-* | paste -sd, -)
run eval run --config live --split dev --only "$ids" --run-id stress-final-full --est-per-scenario 0 --extra "--sim-backend claude-cli --llm claude-cli"
echo "$SHA" > "$MAIN/bench/results/stress-final-full/PINNED_SHA"
run eval score stress-final-full 2>&1 | tail -2
