#!/usr/bin/env bash
# Model-free WhatsApp dry run (docs/whatsapp-setup.md). MOLBHAV_WA_ENABLED=1 is set only on the processes this script
# starts; .env is never edited. Nothing here calls Meta except the bridge and the user's own phone, after `bridge`.
#   world/wa_dryrun.sh up       seed a throwaway run, start the console (8765) and the guard (8780)
#   world/wa_dryrun.sh tunnel   start cloudflared to the guard (8780) and print the callback URL
#   world/wa_dryrun.sh bridge   start the bridge (this is the first thing that sends to Meta: the hello_world template)
#   world/wa_dryrun.sh show     what has arrived from the phone (no numbers printed)
#   world/wa_dryrun.sh down     stop only what this script started (by pid), remove /tmp/wa-dry
set -u
cd "$(dirname "$0")/.."
D=/tmp/wa-dry
export MOLBHAV_LIVE_DIR=$D
mkdir -p "$D/logs"
start() {  # name, command...
  local n=$1; shift
  MOLBHAV_WA_ENABLED=1 nohup nice -n 10 "$@" >"$D/logs/$n.log" 2>&1 &
  echo $! >"$D/$n.pid"; echo "$n started (pid $(cat "$D/$n.pid"))"
}
case "${1:-}" in
  up)
    free -g | awk 'NR==2 && $7<12 {print "less than 12 GB available: ask the coordinator"; exit 1}' || exit 1
    for p in 8765 8780; do ss -ltn | grep -q ":$p " && { echo "port $p is busy"; exit 1; }; done
    uv run python world/wa_dryrun.py seed S02 || exit 1
    start console uv run molbhav ui serve --port 8765
    start guard uv run molbhav ui public --follow --upstream 8765 --port 8780
    sleep 4; curl -s -o /dev/null -w "console %{http_code}\n" http://127.0.0.1:8765/ ;;
  tunnel)
    start tunnel cloudflared tunnel --no-autoupdate --url http://127.0.0.1:8780
    for _ in $(seq 1 20); do
      u=$(grep -o 'https://[a-z0-9-]*\.trycloudflare\.com' "$D/logs/tunnel.log" | head -1)
      [ -n "$u" ] && { echo "callback URL: $u/wa/webhook"; exit 0; }; sleep 1
    done; echo "no tunnel name yet: see $D/logs/tunnel.log" ;;
  bridge) start bridge uv run molbhav wa-bridge --run live-wa-dry --interval 2.5 ;;
  show) uv run python world/wa_dryrun.py show ;;
  down)
    for n in bridge tunnel guard console; do
      [ -f "$D/$n.pid" ] && kill "$(cat "$D/$n.pid")" 2>/dev/null && echo "$n stopped"
    done
    sleep 1; rm -rf "$D"; echo "removed $D" ;;
  *) sed -n 2,9p "$0" ;;
esac
