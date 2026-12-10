#!/usr/bin/env bash
# התקנת רכיב ההתחברות והקבצים בלבד; אינה מאפסת הרשאות או סיסמאות.
set -euo pipefail
SITE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(dirname "$SITE_DIR")"

for file in linux_access.py workspace_service.py workspace.html workspace.css; do
    if [ ! -f "$SITE_DIR/$file" ]; then
        echo "Missing file: site/$file"
        exit 1
    fi
done

sudo install -d -o root -g root -m 755 /usr/local/lib/bit-cafe
sudo install -o root -g root -m 700 \
    "$SITE_DIR/linux_access.py" /usr/local/lib/bit-cafe/linux_access.py

# הנתיב נקבע בהתקנה ומוגן מפני שינוי דרך בקשות מהאתר.
CONFIG_TMP="$(mktemp)"
trap 'rm -f "$CONFIG_TMP"' EXIT
/usr/bin/python3 - "$REPO_DIR" > "$CONFIG_TMP" <<'PY'
import json
import sys
print(json.dumps({'root': sys.argv[1]}))
PY
sudo install -o root -g root -m 600 \
    "$CONFIG_TMP" /usr/local/lib/bit-cafe/workspace.json
sudo /usr/bin/python3 -I /usr/local/lib/bit-cafe/linux_access.py --check
