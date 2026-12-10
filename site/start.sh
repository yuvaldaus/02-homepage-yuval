#!/usr/bin/env bash

set -euo pipefail

SITE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
STATE_DIR="/tmp/bit-cafe-$UID"

mkdir -p "$STATE_DIR"
chmod 700 "$STATE_DIR"

# אם השרת כבר הופעל דרך הסקריפט הזה, לא מפעילים עותק נוסף.
if ! flock -n "$STATE_DIR/server.lock" true; then
    echo "BIT server is already running."
    exit 0
fi

# הרצה ברקע, עם נעילה שמונעת שני עותקים.
nohup flock -n "$STATE_DIR/server.lock" \
    python3 -u "$SITE_DIR/server.py" \
    > "$STATE_DIR/server.log" 2>&1 < /dev/null &

echo "BIT server startup requested on port 8080."
echo "Server log: $STATE_DIR/server.log"
echo "Open port 8080 from the Ports tab."
