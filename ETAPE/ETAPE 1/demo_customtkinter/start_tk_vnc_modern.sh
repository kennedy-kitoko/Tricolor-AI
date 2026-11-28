#!/usr/bin/env bash
set -euo pipefail

DATA_DIR=/data
ZONE_DIR=/data_zone
mkdir -p "$DATA_DIR" "$ZONE_DIR"
shopt -s nullglob
for profile in "$DATA_DIR"/*.json; do
  if [[ -f "$profile" && ! -f "$ZONE_DIR/$(basename "$profile")" ]]; then
    cp "$profile" "$ZONE_DIR/$(basename "$profile")"
  fi
done
shopt -u nullglob
for zone_file in zones_boulevard.json zones_videotraffic.json; do
  if [[ ! -f "$ZONE_DIR/$zone_file" && -f "/app/$zone_file" ]]; then
    cp "/app/$zone_file" "$ZONE_DIR/$zone_file"
  fi
done

rm -f /tmp/tricolor-display-number
Xvfb -displayfd 3 -screen 0 1680x1050x24 -nolisten tcp \
  3>/tmp/tricolor-display-number >/tmp/tricolor-xvfb.log 2>&1 &
XVFB_PID=$!
WM_PID=""
VNC_PID=""
NOVNC_PID=""
APP_PID=""
FILES_PID=""
cleanup() {
  for pid in "$APP_PID" "$FILES_PID" "$NOVNC_PID" "$VNC_PID" "$WM_PID" "$XVFB_PID"; do
    [[ -n "$pid" ]] && kill "$pid" 2>/dev/null || true
  done
}
trap cleanup EXIT INT TERM

for _ in $(seq 1 50); do
  if [[ -s /tmp/tricolor-display-number ]]; then
    DISPLAY=":$(cat /tmp/tricolor-display-number)"
    export DISPLAY
    break
  fi
  sleep 0.2
done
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
python3 /app/recordings_server.py >/tmp/tricolor-recordings.log 2>&1 &
FILES_PID=$!
sleep 1

python /app/app_modern.py &
APP_PID=$!
wait "$APP_PID"
