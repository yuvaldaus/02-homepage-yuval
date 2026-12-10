#!/usr/bin/env bash

# עוצרים אם אחת הפעולות נכשלת.
set -euo pipefail

# מוצאים את תיקיית האתר ואת שורש המאגר.
SITE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(dirname "$SITE_DIR")"

cd "$REPO_DIR"

echo "Preparing BIT classroom environment..."

# 1. בדיקת קבצים נחוצים
for file in server.py linux_users.py index.html login.html admin.html
do
    if [ ! -f "$SITE_DIR/$file" ]; then
        echo "Missing file: site/$file"
        exit 1
    fi
done

# 2. התקנת כלי הרשאות ונעילת תהליך
sudo apt-get update
sudo apt-get install -y python3 acl util-linux git-lfs libcrypt1

# 3. התקנת הרכיב המוגן
sudo install -d \
    -o root -g root -m 755 \
    /usr/local/lib/bit-cafe

sudo install \
    -o root -g root -m 700 \
    "$SITE_DIR/linux_users.py" \
    /usr/local/lib/bit-cafe/linux_users.py

sudo /usr/bin/python3 -I \
    /usr/local/lib/bit-cafe/linux_users.py --check

# 4. יצירת קבוצות והגדרת הרשאות
for role in management marketing kitchen
do
    sudo groupadd -f "bit_$role"

    # תיקיות המעבדה צריכות להיות תיקיות רגילות.
    if [ -L "$role" ]; then
        echo "Refusing symbolic link: $role"
        exit 1
    fi

    mkdir -p "$role"

    sudo find "$role" -type d \
        -exec chgrp "bit_$role" {} +

    sudo find "$role" -type f \
        -exec chgrp "bit_$role" {} +

    # הגדרת הרשאות המעבדה מחדש באופן אחיד
    sudo find "$role" -type d \
        -exec setfacl -b -k {} +

    sudo find "$role" -type f \
        -exec setfacl -b {} +

    # תיקיות: כתיבה לבעלים ולקבוצה, קריאה ומעבר לאחרים.
    # setgid גורם לירושת קבוצת התפקיד.
    sudo find "$role" -type d \
        -exec chmod 2775 {} +

    # קבצים: כתיבה לבעלים ולקבוצה, קריאה לאחרים.
    sudo find "$role" -type f \
        -exec chmod u+rw,g+rw,o+r,o-w {} +

    # הרשאות ברירת מחדל לתוכן חדש
    sudo find "$role" -type d \
        -exec setfacl \
        -m d:u::rwx,d:g::rwx,d:m::rwx,d:o::r-x {} +
done

# 5. יצירת משתמשי ההדגמה
# קטע Python קטן מעביר את הנתונים לרכיב המוגן.
# הסיסמאות כאן הן סיסמאות הדגמה ידועות בלבד.
python3 - <<'PY'
import grp
import json
import pwd
import subprocess

from pathlib import Path

# שמות ותפקידים שנשמרו עבור המעבדה.
saved_users = json.loads(
    Path("site/lab_users.json").read_text(encoding="utf-8")
)

# בסביבה חדשה בלבד: סיסמת ההדגמה היא שם המשתמש.
users = [
    (user["username"], user["username"], user["role"])
    for user in saved_users
]

helper = "/usr/local/lib/bit-cafe/linux_users.py"

for username, password, role in users:
    expected_group = grp.getgrnam(f"bit_{role}")

    try:
        existing = pwd.getpwnam(username)
    except KeyError:
        existing = None

    if existing is not None:
        # לא דורסים חשבון קיים או מאפסים את סיסמתו.
        if (
            existing.pw_gid != expected_group.gr_gid
            or existing.pw_shell != "/usr/sbin/nologin"
        ):
            raise SystemExit(
                f"Existing user {username} has different settings. "
                "No changes were made to this account. "
                "Check it before continuing."
            )

        print(f"Keeping existing user: {username}")
        continue

    request = {
        "username": username,
        "password": password,
        "role": role,
    }

    result = subprocess.run(
        ["sudo", "-n", "/usr/bin/python3", "-I", helper],
        input=json.dumps(request),
        text=True,
        capture_output=True,
    )

    if result.returncode != 0:
        raise SystemExit(
            f"Could not create {username}: "
            f"{result.stdout or result.stderr}"
        )

    print(f"Created Linux user: {username} ({role})")
PY

bash "$SITE_DIR/install_access.sh"

echo "BIT environment setup completed."

