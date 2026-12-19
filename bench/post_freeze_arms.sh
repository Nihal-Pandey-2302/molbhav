#!/usr/bin/env bash
# Post-freeze plan steps 3-6 (bench/results/post-freeze-plan.md): the ten holdout2 arms, serial, one SIE job at a time.
# usage: bench/post_freeze_arms.sh <freeze-sha> [config:repeats ...]   (default live:3 all-sie:3 full:2 baseline:2)
# Between arms: >= 12 GB available, then `eval infra-scan` on the arm's runs. An arm with infra hits stops the script
# (it is rerun by hand, not scored). Output: bench/results/post-freeze-arms-<date>.log
set -u
SHA=${1:?usage: post_freeze_arms.sh <freeze-sha> [config:repeats ...]}
shift
ARMS=("$@"); [ ${#ARMS[@]} -gt 0 ] || ARMS=(live:3 all-sie:3 full:2 baseline:2)
MAIN=$(cd "$(dirname "$0")/.." && pwd)
LOG=$MAIN/bench/results/post-freeze-arms-$(date +%F).log
cd "$MAIN" || exit 1
# the pinned worktree has no .env, so the Serverless key must come from the environment (the first live attempt ran
# without it: every guard call said "no SIE_API_KEY" and fell back to a classifier that was not loaded)
set -a; . "$MAIN/.env"; set +a
[ -n "${SIE_API_KEY:-}" ] || { echo "SIE_API_KEY missing"; exit 1; }
export MOLBHAV_SIM_WALKAWAY=1
say() { echo "$(date +%H:%M:%S) $*" | tee -a "$LOG"; }
for a in "${ARMS[@]}"; do
  cfg=${a%%:*}; n=${a##*:}
  while [ "$(free -g | awk 'NR==2{print $7}')" -lt 12 ]; do say "waiting: <12 GB available"; sleep 60; done
  WU=$MAIN/bench/cache/wt-h2-$SHA/bench/sie_usage.jsonl
  U0=$(( $(wc -l < "$WU" 2>/dev/null || echo 0) + 1 ))
  say "arm $cfg x$n start ($SHA)"
  nice -n 10 uv run molbhav eval h2-run --configs "$cfg" --split holdout2 --repeats "$n" --sha "$SHA" --tag=-final >> "$LOG" 2>&1
  rc=$?
  say "arm $cfg x$n h2-run exit $rc"
  ids=(); for k in $(seq 1 "$n"); do ids+=("h2-final-$cfg-r$k"); done
  uv run python -m molbhav.eval.guard_fallbacks "$WU" "$U0" "$MAIN/bench/results/guard-fallbacks-$cfg-$(date +%F).txt"
  say "arm $cfg chat fallbacks: $(sed -n 3,6p "$MAIN/bench/results/guard-fallbacks-$cfg-$(date +%F).txt" | cut -c1-110 | tr '\n' ' ')"
  # tripwire (not a scoring rule): over a quarter of the arm's guard calls fell back means the arm did not run the
  # configured path; stop here so a person looks before the next arm
  python3 - "$MAIN/bench/results/guard-fallbacks-$cfg-$(date +%F).txt" <<'PY' || { say "STOP: no_key fallback, or over 25% of guard/intent calls fell back, in $cfg (see the guard-fallbacks file); 10-25% needs coord before scoring"; exit 4; }
import re, sys
bad = False
for l in open(sys.argv[1]):
    m = re.match(r"- (guard|intent): (\d+) calls, (\d+) with a fallback.*reasons (.*)$", l)
    if not m:
        continue
    n, f = int(m[2]), int(m[3])
    if "no_key" in m[4] or (n and f / n > 0.25):
        bad = True
sys.exit(1 if bad else 0)
PY
  scan=$MAIN/bench/results/infra-scan-$cfg-$(date +%F)
  uv run molbhav eval infra-scan "${ids[@]}" > "$scan.txt" 2>&1
  cp "$MAIN/bench/results/infra-scan/SUMMARY.md" "$scan.md" 2>/dev/null
  uv run molbhav eval infra-scan > /dev/null 2>&1  # restore the every-run scan (README reads it); the per-arm copy is above
  say "arm $cfg infra-scan: $(head -1 "$scan.txt" | cut -c1-90)"
  [ "$rc" -eq 0 ] || { say "STOP: h2-run exit $rc"; exit "$rc"; }
  head -1 "$scan.txt" | grep -q "^0 infra-affected" || { say "STOP: infra hits in $cfg; rerun the arm, do not score"; exit 3; }
done
say "all arms done"
