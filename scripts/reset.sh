#!/usr/bin/env bash
# flutter-toolkit - restart the running server (macOS / Linux).
PORT="${FTK_PORT:-8742}"
URL="http://127.0.0.1:$PORT"
LABEL="com.flutter-toolkit.server"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
UNIT="flutter-toolkit.service"

up()        { curl -sf -m 1 -o /dev/null "$URL/api/health"; }
wait_up()   { for _ in $(seq 1 40); do up && return 0; sleep 0.5; done; return 1; }
wait_down() { for _ in $(seq 1 20); do up || return 0; sleep 0.5; done; return 1; }

free_port() {
    local pids
    pids=$(lsof -ti tcp:"$PORT" -sTCP:LISTEN 2>/dev/null || true)
    [ -z "$pids" ] && return 0
    echo "Port $PORT still held by PID(s): $pids - stopping..."
    kill $pids 2>/dev/null || true
    sleep 1
    pids=$(lsof -ti tcp:"$PORT" -sTCP:LISTEN 2>/dev/null || true)
    [ -n "$pids" ] && kill -9 $pids 2>/dev/null || true
}

finish() {
    if wait_up; then echo "Server is up: $URL"; exit 0; fi
    echo "Server did not come back. Check log/server.log and: launchctl print gui/$(id -u)/$LABEL"
    exit 1
}

restart_launchd() {
    local uid; uid=$(id -u)
    echo "Restarting LaunchAgent $LABEL..."
    launchctl bootout "gui/$uid/$LABEL" 2>/dev/null || true
    wait_down || true
    free_port
    for _ in 1 2 3 4 5; do          # bootstrap right after bootout can fail with EIO
        launchctl bootstrap "gui/$uid" "$PLIST" 2>/dev/null && return 0
        sleep 1
    done
    launchctl bootstrap "gui/$uid" "$PLIST"   # last try, shows the real error
}

case "$(uname -s)" in
Darwin*)
    if [ -f "$PLIST" ]; then
        if restart_launchd; then finish; else exit 1; fi
    fi ;;
Linux*)
    if command -v systemctl >/dev/null 2>&1 && \
       systemctl --user is-enabled "$UNIT" >/dev/null 2>&1; then
        echo "Restarting systemd --user service $UNIT..."
        systemctl --user restart "$UNIT" && finish
        exit 1
    fi ;;
esac

echo "No installed service found. Calling /api/restart..."
if ! curl -s -X POST "$URL/api/restart" | grep -q '"ok":true'; then
    echo "Server not reachable at $URL"; exit 1
fi
wait_down || true
finish