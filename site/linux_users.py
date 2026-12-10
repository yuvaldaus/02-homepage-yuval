# ==========================================
# יצירת משתמשי Linux עבור קפה BIT
#
# הקובץ מופעל על ידי השרת באמצעות רכיב מורשה.
# הסיסמה מתקבלת דרך קלט התהליך, ולא דרך שורת הפקודה.
# ==========================================

import grp
import json
import os
import pwd
import re
import subprocess
import sys


# 1. קבוצת Linux לכל תפקיד באתר
# התחילית bit_ מפרידה בין קבוצות הקורס לקבוצות אחרות.
ROLE_GROUPS = {
    "management": "bit_management",
    "marketing": "bit_marketing",
    "kitchen": "bit_kitchen",
}

# פקודות המערכת שבהן נשתמש
GROUPADD = "/usr/sbin/groupadd"
USERADD = "/usr/sbin/useradd"
CHPASSWD = "/usr/sbin/chpasswd"
NOLOGIN = "/usr/sbin/nologin"


# 2. שליחת תשובה מסודרת לשרת
def reply(ok, message, **details):
    result = {
        "ok": ok,
        "message": message,
        **details,
    }

    print(json.dumps(result, ensure_ascii=False))


# 3. הרצת פקודת Linux
def run_command(arguments, input_text=None):
    # הרשימה מועברת ישירות לתהליך.
    # לא משתמשים ב-shell ולא מרכיבים פקודה ממחרוזת.
    return subprocess.run(
        arguments,
        input=input_text,
        text=True,
        capture_output=True,
        timeout=30,
        check=False,
        env={
            "PATH": "/usr/sbin:/usr/bin:/sbin:/bin",
            "LANG": "C.UTF-8",
        },
    )


# 4. בדיקת הנתונים שהגיעו מהאתר
def validate(data):
    if not isinstance(data, dict):
        raise ValueError("מבנה הבקשה אינו תקין")

    username = data.get("username", "")
    password = data.get("password", "")
    role = data.get("role", "")

    if not all(isinstance(value, str)
               for value in (username, password, role)):
        raise ValueError("כל השדות חייבים להיות טקסט")

    # אות קטנה בתחילת השם; אחריה אותיות קטנות, ספרות או קו תחתון.
    if not re.fullmatch(r"[a-z][a-z0-9_]{0,30}", username):
        raise ValueError("שם המשתמש אינו תקין")

    if username in {"admin", "root", "codespace", "nobody"}:
        raise ValueError("שם המשתמש הזה שמור")

    if role not in ROLE_GROUPS:
        raise ValueError("התפקיד אינו מוכר")

    # סיסמאות קצרות מותרות כאן לצורך ההדגמה שביקשת.
    # מונעים תווים שיכולים לשבש את הקלט של chpasswd.
    if not 1 <= len(password) <= 128:
        raise ValueError("יש להזין סיסמה באורך 1 עד 128 תווים")

    if any(character in password for character in "\r\n:\x00"):
        raise ValueError("הסיסמה כוללת תו שאינו מותר")

    return username, password, role


# 5. יצירת משתמש Linux
def create_user(username, password, role):
    # לא משנים ולא דורסים משתמש שכבר קיים במערכת.
    try:
        pwd.getpwnam(username)
    except KeyError:
        pass
    else:
        raise ValueError(
            "משתמש Linux בשם הזה כבר קיים. לא בוצע בו שינוי."
        )

    group_name = ROLE_GROUPS[role]

    # יוצרים את קבוצת התפקיד אם היא עדיין אינה קיימת.
    try:
        grp.getgrnam(group_name)
    except KeyError:
        result = run_command([GROUPADD, group_name])

        if result.returncode != 0:
            raise RuntimeError("יצירת קבוצת התפקיד נכשלה")

    # יצירת חשבון ללא תיקיית בית וללא כניסה אינטראקטיבית.
    # המשתמש ייכנס דרך האתר, ולא דרך SSH.
    result = run_command([
        USERADD,
        "--no-create-home",
        "--no-user-group",
        "--gid", group_name,
        "--shell", NOLOGIN,
        username,
    ])

    if result.returncode != 0:
        raise RuntimeError("יצירת משתמש Linux נכשלה")

    # הסיסמה מועברת בקלט ולא מופיעה בארגומנטים של התהליך.
    result = run_command(
        [CHPASSWD],
        input_text=f"{username}:{password}\n",
    )

    if result.returncode != 0:
        raise RuntimeError(
            "החשבון נוצר, אבל הגדרת הסיסמה נכשלה. "
            "יש לבדוק אותו בטרמינל לפני ניסיון נוסף."
        )

    user = pwd.getpwnam(username)

    reply(
        True,
        "משתמש Linux נוצר בהצלחה",
        username=username,
        role=role,
        group=group_name,
        uid=user.pw_uid,
    )


# 6. נקודת הכניסה לרכיב
def main():
    if os.geteuid() != 0:
        raise RuntimeError("רכיב יצירת המשתמשים דורש הרשאות מנהל מערכת")

    for command in (GROUPADD, USERADD, CHPASSWD, NOLOGIN):
        if not os.path.isfile(command) or not os.access(command, os.X_OK):
            raise RuntimeError(f"חסרה פקודת מערכת: {command}")

    # בדיקת התקנה בלבד — אינה יוצרת משתמשים.
    if sys.argv[1:] == ["--check"]:
        reply(True, "רכיב יצירת המשתמשים מוכן")
        return

    if len(sys.argv) != 1:
        raise ValueError("ארגומנטים לא מוכרים")

    # הגבלת גודל הקלט
    raw_data = sys.stdin.buffer.read(8193)

    if len(raw_data) > 8192:
        raise ValueError("הבקשה גדולה מדי")

    data = json.loads(raw_data.decode("utf-8"))
    username, password, role = validate(data)

    create_user(username, password, role)


if __name__ == "__main__":
    try:
        main()

    except (ValueError, RuntimeError) as error:
        reply(False, str(error))
        sys.exit(1)

    except subprocess.TimeoutExpired:
        reply(
            False,
            "פעולת המערכת ארכה יותר מדי זמן. "
            "יש לבדוק אם החשבון נוצר לפני ניסיון נוסף.",
        )
        sys.exit(1)

    except Exception:
        reply(False, "אירעה שגיאת מערכת במהלך הפעולה")
        sys.exit(1)
