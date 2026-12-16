#!/usr/bin/env bash
# Model-free WhatsApp dry run (docs/whatsapp-setup.md). MOLBHAV_WA_ENABLED=1 is set only on the processes this script
# starts; .env is never edited. Nothing here calls Meta except the bridge and the user's own phone, after `bridge`.
#   world/wa_dryrun.sh up       seed a throwaway run, start the console (8765) and the guard (8780)
#   world/wa_dryrun.sh funnel   Tailscale Funnel :8443 -> the guard (8780) via pkexec; the URL is MOLBHAV_PUBLIC_URL (.env), not printed
#   world/wa_dryrun.sh funnel-off  turn Funnel :8443 off (never touches the 443 serve, never `reset`)
#   world/wa_dryrun.sh check    read-only: webhook subscription active, pointed at MOLBHAV_PUBLIC_URL, app subscribed to the WABA
#   world/wa_dryrun.sh record   write world/results/wa-live-<date>/ (counts only); `down` does this first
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
  funnel)
    pkexec tailscale funnel --bg --https=8443 8780 >"$D/logs/funnel.log" 2>&1 && echo "funnel on :8443 -> guard 8780; webhook URL is MOLBHAV_PUBLIC_URL + /wa/webhook (set in .env, not shown)" \
      || { echo "funnel failed: see $D/logs/funnel.log"; exit 1; } ;;
  funnel-off)
    pkexec tailscale funnel --https=8443 off && echo "funnel :8443 off" ;;
  check) uv run python -m molbhav.world.wa_check ;;
  record) uv run python -m molbhav.world.wa_record --live "$D" --run live-wa-dry --label "${2:-dryrun}" ;;
  bridge) start bridge uv run molbhav wa-bridge --run live-wa-dry --interval 2.5 ;;
  show) uv run python world/wa_dryrun.py show ;;
  down)
    [ -d "$D/live-wa-dry" ] && { uv run python -m molbhav.world.wa_record --live "$D" --run live-wa-dry --label dryrun || echo "record failed"; }
    tailscale funnel status 2>/dev/null | grep -qE ':8443.*Funnel on' && { pkexec tailscale funnel --https=8443 off && echo "funnel :8443 off"; }
    for n in bridge tunnel guard console; do
      [ -f "$D/$n.pid" ] && kill "$(cat "$D/$n.pid")" 2>/dev/null && echo "$n stopped"
    done
    sleep 1; rm -rf "$D"; echo "removed $D" ;;
  *) sed -n 2,9p "$0" ;;
esac
