#!/usr/bin/env bash
# FA33 interleaved A,B,A,B at n=1 then n=3. A = defaults, B = guard_skip. Run only in the booked quiet window.
set -u
cd "$(dirname "$0")/../.."
E=~/.cache/molbhav/evidence/fa33/ab; mkdir -p $E
for n in 1 3; do
  for i in 1 2; do
    for arm in A B; do
      s='{}'; [ $arm = B ] && s='{"guard_skip": true}'
      free -g | awk '/Mem/{print "avail_gb",$7}'
      nice -n 10 uv run molbhav live load --n $n --root $E/$arm-n$n-$i --out $E/$arm-n$n-$i.json --settings "$s" --timeout 900 > $E/$arm-n$n-$i.log 2>&1
      echo "$arm n=$n rep=$i exit=$?"
    done
  done
done
for arm in A B; do for n in 1 3; do
  uv run python dev/fa33/waterfall.py ab-$arm-n$n $E/$arm-n$n-1 $E/$arm-n$n-2
done; done
uv run python dev/fa33/cascade_report.py $E || { echo "FAILED: cascade_error > 0 in an arm (see above)"; exit 1; }
echo DONE
