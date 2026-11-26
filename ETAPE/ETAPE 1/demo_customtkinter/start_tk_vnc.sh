#!/usr/bin/env bash
set -euo pipefail

export DISPLAY="${DISPLAY:-:99}"
DATA_DIR="${TRICOLOR_DATA_DIR:-/data}"
mkdir -p "$DATA_DIR"
for zone_file in zones_boulevard.json zones_videotraffic.json; do
  if [[ ! -f "$DATA_DIR/$zone_file" && -f "/app/$zone_file" ]]; then
    cp "/app/$zone_file" "$DATA_DIR/$zone_file"
  fi
done

Xvfb "$DISPLAY" -screen 0 1600x1000x24 -nolisten tcp >/tmp/tricolor-xvfb.log 2>&1 &
XVFB_PID=$!
WM_PID=""
VNC_PID=""
NOVNC_PID=""
APP_PID=""
cleanup() {
  for pid in "$APP_PID" "$NOVNC_PID" "$VNC_PID" "$WM_PID" "$XVFB_PID"; do
    [[ -n "$pid" ]] && kill "$pid" 2>/dev/null || true
  done
}
trap cleanup EXIT INT TERM

for _ in $(seq 1 50); do
  if xdpyinfo -display "$DISPLAY" >/dev/null 2>&1; then break; fi
  sleep 0.2
done
xdpyinfo -display "$DISPLAY" >/dev/null

fluxbox >/tmp/tricolor-window-manager.log 2>&1 &
WM_PID=$!
x11vnc -display "$DISPLAY" -forever -shared -localhost -nopw -rfbport 5900 >/tmp/tricolor-vnc.log 2>&1 &
VNC_PID=$!
websockify --web=/usr/share/novnc 6080 127.0.0.1:5900 >/tmp/tricolor-novnc.log 2>&1 &
NOVNC_PID=$!
sleep 1

python /app/app.py &
APP_PID=$!
wait "$APP_PID"

