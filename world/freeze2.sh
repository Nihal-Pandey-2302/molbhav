#!/usr/bin/env bash
# Freeze 2 sign-off for the sim: fingerprint + 2,000-seed money/limits/basket fuzz + tests/sim,
# on a clean detached worktree at the named SHA. Nothing runs without --go. Not before Thu 17 Dec 21:00.
# usage: world/freeze2.sh <sha> --go
set -u
SHA="${1:-}"; GO="${2:-}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
[ -n "$SHA" ] && [ "$GO" = "--go" ] || { echo "usage: $0 <sha> --go   (not before freeze 2)"; exit 2; }
SHORT="$(git -C "$ROOT" rev-parse --short=8 "$SHA")" || exit 2
AVAIL="$(free -g | awk '/^Mem:/{print $7}')"
[ "$AVAIL" -ge 12 ] || { echo "only ${AVAIL} GB available (need 12)"; exit 3; }
OUT="$ROOT/world/results/freeze2-$(date +%F)/$SHORT"; mkdir -p "$OUT"
WT="${TMPDIR:-/tmp}/molbhav-freeze2-$SHORT"
git -C "$ROOT" worktree add --detach "$WT" "$SHA" >/dev/null || exit 2
PY="$ROOT/.venv/bin/python"; export PYTHONPATH="$WT/src"
cd "$WT" || exit 2
: > "$OUT/exits.txt"
run() { n="$1"; shift; nice -n 10 "$@" > "$OUT/$n.log" 2>&1; echo "$n exit $?" >> "$OUT/exits.txt"; }
run fingerprint "$PY" -m molbhav.world.fingerprint --write
cp -f "$WT"/world/results/sim-fingerprint-*.txt "$ROOT/world/results/" 2>/dev/null
for m in money_fuzz money_fuzz_limits money_fuzz_basket money_fuzz_stage; do
  run "$m" "$PY" -m "molbhav.sim.$m" --seeds 2000 --out "$OUT/$m"
done
run gates "$PY" -m pytest tests/sim -q -p no:cacheprovider
echo done >> "$OUT/exits.txt"
cd "$ROOT" && git worktree remove --force "$WT"
cat "$OUT/exits.txt"
