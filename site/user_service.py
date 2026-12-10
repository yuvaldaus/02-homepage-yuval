# ==========================================
# הקשר בין האתר לבין משתמשי Linux
# ==========================================

import grp
import json
import pwd
import subprocess

from threading import Lock


ROLE_LABELS = {
    "management": "מנהל",
    "marketing": "שיווק",
    "kitchen": "מטבח",
}

HELPER_PATH = "/usr/local/lib/bit-cafe/linux_users.py"

# מונע שתי פעולות יצירה במקביל דרך האתר
CREATE_LOCK = Lock()


def list_users():
    """קריאת המשתמשים ששייכים לקבוצות BIT מתוך Linux."""

    role_groups = {}

    for role in ROLE_LABELS:
        try:
            role_groups[role] = grp.getgrnam(f"bit_{role}")
        except KeyError:
            continue

    users = []

    for account in pwd.getpwall():
        matching_roles = []

        for role, group in role_groups.items():
            # משתמש יכול להשתייך לקבוצה ראשית או נוספת.
            if (
                account.pw_gid == group.gr_gid
                or account.pw_name in group.gr_mem
            ):
                matching_roles.append(role)

        if not matching_roles:
            continue

        users.append({
            "username": account.pw_name,
            "uid": account.pw_uid,
            "roles": " / ".join(
                ROLE_LABELS[role] for role in matching_roles
            ),
            "groups": ", ".join(
                f"bit_{role}" for role in matching_roles
            ),
        })

    return sorted(users, key=lambda user: user["username"])


def create_user(username, password, role):
    """בקשה מהרכיב המוגן ליצור משתמש Linux."""

    if role not in ROLE_LABELS:
        return {
            "ok": False,
            "message": "יש לבחור תפקיד תקין.",
        }

    request = {
        "username": username,
        "password": password,
        "role": role,
    }

    with CREATE_LOCK:
        try:
            result = subprocess.run(
                [
                    "sudo",
                    "-n",
                    "/usr/bin/python3",
                    "-I",
                    HELPER_PATH,
                ],
                input=json.dumps(request),
                text=True,
                capture_output=True,
                timeout=90,
            )

        except subprocess.TimeoutExpired:
            return {
                "ok": False,
                "message": (
                    "הפעולה ארכה יותר מדי זמן. "
                    "בדקו את רשימת המשתמשים לפני ניסיון נוסף."
                ),
            }

        except OSError:
            return {
                "ok": False,
                "message": "לא ניתן להפעיל את רכיב יצירת המשתמשים.",
            }

    try:
        response = json.loads(result.stdout)
    except (ValueError, TypeError):
        return {
            "ok": False,
            "message": (
                "רכיב יצירת המשתמשים לא החזיר תשובה תקינה. "
                "יש לבדוק את התקנתו ואת הרשאת הפעלתו."
            ),
        }

    if not isinstance(response, dict):
        return {
            "ok": False,
            "message": "התקבלה תשובה לא תקינה מרכיב המערכת.",
        }

    if result.returncode != 0 or response.get("ok") is not True:
        return {
            "ok": False,
            "message": str(response.get(
                "message",
                "יצירת המשתמש נכשלה.",
            )),
        }

    return {
        "ok": True,
        "message": f"המשתמש {username} נוצר בהצלחה במערכת Linux.",
    }
