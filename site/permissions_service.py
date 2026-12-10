# קריאת הרשאות בלבד — אין כאן שינוי בהרשאות.
import grp
import pwd
import stat
import subprocess

from html import escape
from pathlib import Path


# תיקיות המעבדה נמצאות בשורש המאגר, ליד site.
REPO_DIR = Path(__file__).resolve().parent.parent

FOLDERS = {
    "kitchen": "מטבח",
    "management": "הנהלה",
    "marketing": "שיווק",
}


def render_permissions():
    """קורא את הרשאות התיקיות ומחזיר HTML להצגה באדמין."""

    cards = []

    for folder, title in FOLDERS.items():
        path = REPO_DIR / folder

        parts = [
            '<article class="permission-folder">',
            f"<h3>{title} — "
            f'<code dir="ltr">{folder}</code></h3>',
        ]

        try:
            info = path.lstat()

            # לא עוקבים אחר קישורים לתיקיות אחרות.
            if not stat.S_ISDIR(info.st_mode):
                parts.append(
                    "<p>הנתיב אינו תיקייה רגילה.</p>"
                )
                parts.append("</article>")
                cards.append("".join(parts))
                continue

            try:
                owner = pwd.getpwuid(info.st_uid).pw_name
            except KeyError:
                owner = str(info.st_uid)

            try:
                group = grp.getgrgid(info.st_gid).gr_name
            except KeyError:
                group = str(info.st_gid)

            mode = stat.filemode(info.st_mode)
            number = format(stat.S_IMODE(info.st_mode), "04o")

            for label, value in (
                ("בעלים", owner),
                ("קבוצה", group),
                ("הרשאות", mode),
                ("ייצוג מספרי", number),
            ):
                parts.append(
                    f"<p><strong>{label}:</strong> "
                    f'<code dir="ltr">{escape(value)}</code></p>'
                )

            # ACL כולל גם הרשאות ברירת מחדל לתוכן חדש.
            try:
                result = subprocess.run(
                    ["getfacl", "-p", "--", str(path)],
                    capture_output=True,
                    text=True,
                    timeout=3,
                )

                if result.returncode == 0:
                    parts.append(
                        "<details>"
                        "<summary>הצגת ACL מתוך Linux</summary>"
                        f'<pre dir="ltr">{escape(result.stdout)}</pre>'
                        "</details>"
                    )
                else:
                    parts.append(
                        "<p>קריאת ACL נכשלה. "
                        "אין להסיק מכך שאין ACL.</p>"
                    )

            except FileNotFoundError:
                parts.append(
                    "<p>הכלי getfacl אינו מותקן. "
                    "יש להריץ את סקריפט ההקמה.</p>"
                )

            except subprocess.TimeoutExpired:
                parts.append("<p>קריאת ACL ארכה יותר מדי זמן.</p>")

            except (OSError, UnicodeError):
                parts.append("<p>לא ניתן לקרוא את נתוני ACL.</p>")

        except FileNotFoundError:
            parts.append("<p>התיקייה אינה קיימת בסביבה הזאת.</p>")

        except PermissionError:
            parts.append("<p>אין לשרת הרשאה לקרוא את פרטי התיקייה.</p>")

        except OSError:
            parts.append("<p>אירעה שגיאה בקריאת פרטי התיקייה.</p>")

        parts.append("</article>")
        cards.append("".join(parts))

    return "".join(cards)
