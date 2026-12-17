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
export MOLBHAV_SIM_WALKAWAY=1
say() { echo "$(date +%H:%M:%S) $*" | tee -a "$LOG"; }
for a in "${ARMS[@]}"; do
  cfg=${a%%:*}; n=${a##*:}
  while [ "$(free -g | awk 'NR==2{print $7}')" -lt 12 ]; do say "waiting: <12 GB available"; sleep 60; done
  say "arm $cfg x$n start ($SHA)"
  nice -n 10 uv run molbhav eval h2-run --configs "$cfg" --split holdout2 --repeats "$n" --sha "$SHA" --tag=-final >> "$LOG" 2>&1
  rc=$?
  say "arm $cfg x$n h2-run exit $rc"
  ids=(); for k in $(seq 1 "$n"); do ids+=("h2-final-$cfg-r$k"); done
  scan=$MAIN/bench/results/infra-scan-$cfg-$(date +%F)
  uv run molbhav eval infra-scan "${ids[@]}" > "$scan.txt" 2>&1
  cp "$MAIN/bench/results/infra-scan/SUMMARY.md" "$scan.md" 2>/dev/null
  say "arm $cfg infra-scan: $(head -1 "$scan.txt" | cut -c1-90)"
  [ "$rc" -eq 0 ] || { say "STOP: h2-run exit $rc"; exit "$rc"; }
  head -1 "$scan.txt" | grep -q "^0 infra-affected" || { say "STOP: infra hits in $cfg; rerun the arm, do not score"; exit 3; }
done
say "all arms done"
