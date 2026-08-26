#!/usr/bin/env bash
# Start or stop the local development server on a fixed port.
#   scripts/devserver.sh start [port]
#   scripts/devserver.sh stop
#   scripts/devserver.sh status
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PIDFILE="$ROOT/instance/devserver.pid"
LOGFILE="$ROOT/instance/devserver.log"
PORT="${2:-5055}"

mkdir -p "$ROOT/instance"

case "${1:-start}" in
  start)
    if [ -f "$PIDFILE" ] && kill -0 "$(cat "$PIDFILE")" 2>/dev/null; then
      echo "already running (pid $(cat "$PIDFILE"))"
      exit 0
    fi
    cd "$ROOT"
    GLUCOTRACK_CONFIG=development RELOAD=0 PORT="$PORT" HOST=127.0.0.1 \
      setsid nohup python3 run.py > "$LOGFILE" 2>&1 < /dev/null &
    echo $! > "$PIDFILE"
    for _ in $(seq 1 40); do
      if curl -fsS -o /dev/null "http://127.0.0.1:$PORT/api/v1/health"; then
        echo "started on http://127.0.0.1:$PORT (pid $(cat "$PIDFILE"))"
        exit 0
      fi
      sleep 0.25
    done
    echo "failed to start; last log lines:"
    tail -20 "$LOGFILE"
    exit 1
    ;;
  stop)
    if [ -f "$PIDFILE" ]; then
      kill "$(cat "$PIDFILE")" 2>/dev/null && echo "stopped pid $(cat "$PIDFILE")"
      rm -f "$PIDFILE"
    else
      echo "not running"
    fi
    ;;
  status)
    if [ -f "$PIDFILE" ] && kill -0 "$(cat "$PIDFILE")" 2>/dev/null; then
      echo "running (pid $(cat "$PIDFILE"))"
    else
      echo "not running"
    fi
    ;;
  *)
    echo "usage: $0 {start|stop|status} [port]" >&2
    exit 2
    ;;
esac
