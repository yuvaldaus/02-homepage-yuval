# ==========================================
# שרת קפה BIT
# שלב נוכחי: התחברות admin והתנתקות
# הפעלה משורש המאגר: python3 site/server.py
# ==========================================

from html import escape
from user_service import list_users, create_user
from permissions_service import render_permissions

import hashlib
import hmac
import secrets
import time

from http.cookies import SimpleCookie, CookieError
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from threading import Lock
from urllib.parse import parse_qs, urlsplit


# ==========================================
# 1. הגדרות האתר
# ==========================================

SITE_FOLDER = Path(__file__).resolve().parent
PORT = 8080

# משך ההתחברות: שעתיים
SESSION_SECONDS = 2 * 60 * 60

# קבצים ציבוריים בלבד.
# admin.html אינו ציבורי!
PUBLIC_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/login.html": ("login.html", "text/html; charset=utf-8"),
    "/cafe.png": ("cafe.png", "image/png"),
    "/cafe.jpg": ("cafe.jpg", "image/jpeg"),
    "/password.js": ("password.js", "text/javascript; charset=utf-8"),
}


# ==========================================
# 2. חשבון ההדגמה admin
# זהו חשבון של האתר, לא משתמש Linux.
# בהמשך נוסיף אחסון קבוע למשתמשים.
# ==========================================

ADMIN_SALT = secrets.token_bytes(16)


def hash_password(password):
    """יצירת גיבוב לסיסמה במקום השוואת סיסמאות גלויות."""

    return hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        ADMIN_SALT,
        600_000,
    )


# סיסמת ההדגמה הראשונית
ADMIN_PASSWORD_HASH = hash_password("admin")


def valid_login(username, password):
    """בדיקת פרטי ההתחברות בצד השרת."""

    password_matches = hmac.compare_digest(
        hash_password(password),
        ADMIN_PASSWORD_HASH,
    )

    return username == "admin" and password_matches


# ==========================================
# 3. ניהול התחברויות
# הדפדפן מקבל מזהה אקראי בלבד בעוגייה.
# פרטי ההתחברות נשמרים בזיכרון השרת.
# ==========================================

SESSIONS = {}
SESSION_LOCK = Lock()
COOKIE_NAME = "bit_session"


def create_session():
    """יצירת התחברות חדשה ואסימון הגנה לטפסים."""

    token = secrets.token_urlsafe(32)

    session = {
        "username": "admin",
        "csrf_token": secrets.token_urlsafe(32),
        "expires": time.time() + SESSION_SECONDS,
    }

    with SESSION_LOCK:
        # ניקוי התחברויות שפג תוקפן
        for old_token in list(SESSIONS):
            if SESSIONS[old_token]["expires"] <= time.time():
                del SESSIONS[old_token]

        SESSIONS[token] = session

    return token


# ==========================================
# 4. טיפול בבקשות הדפדפן
# ==========================================

class CafeHandler(BaseHTTPRequestHandler):

    def send_content(self, status, content, content_type):
        """שליחת תוכן לדפדפן."""

        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()

        self.wfile.write(content)

    def send_message(self, status, message):
        """שליחת הודעה בעברית."""

        self.send_content(
            status,
            message.encode("utf-8"),
            "text/plain; charset=utf-8",
        )

    def redirect(self, location, cookie=None):
        """העברת הדפדפן לעמוד אחר."""

        self.send_response(303)
        self.send_header("Location", location)
        self.send_header("Content-Length", "0")
        self.send_header("Cache-Control", "no-store")

        if cookie is not None:
            self.send_header("Set-Cookie", cookie)

        self.end_headers()

    def get_session_token(self):
        """קריאת מזהה ההתחברות מהעוגייה."""

        cookies = SimpleCookie()

        try:
            cookies.load(self.headers.get("Cookie", ""))
            cookie = cookies.get(COOKIE_NAME)
            return cookie.value if cookie else None

        except CookieError:
            return None

    def get_session(self):
        """מציאת התחברות תקפה בזיכרון השרת."""

        token = self.get_session_token()

        with SESSION_LOCK:
            session = SESSIONS.get(token)

            if session is None:
                return None

            if session["expires"] <= time.time():
                del SESSIONS[token]
                return None

            return session.copy()

    def read_form(self):
        """קריאת טופס קטן שנשלח בבקשת POST."""

        content_type = self.headers.get("Content-Type", "")
        content_type = content_type.split(";")[0].strip().lower()

        if content_type != "application/x-www-form-urlencoded":
            raise ValueError("סוג טופס לא נתמך")

        length = int(self.headers.get("Content-Length", "0"))

        if length <= 0 or length > 8192:
            raise ValueError("גודל טופס לא תקין")

        body = self.rfile.read(length).decode("utf-8")

        fields = parse_qs(
            body,
            keep_blank_values=True,
            max_num_fields=10,
        )

        # לא מקבלים כמה ערכים עבור אותו שדה
        if any(len(values) != 1 for values in fields.values()):
            raise ValueError("שדות כפולים בטופס")

        return {
            name: values[0]
            for name, values in fields.items()
        }

    def send_public_file(self, filename, content_type):
        """קריאת קובץ ציבורי מתוך תיקיית site."""

        try:
            content = (SITE_FOLDER / filename).read_bytes()

        except FileNotFoundError:
            self.send_message(404, "הקובץ לא נמצא")
            return

        except PermissionError:
            self.send_message(403, "אין לשרת הרשאת קריאה לקובץ")
            return

        except OSError:
            self.send_message(500, "אירעה שגיאה בקריאת הקובץ")
            return

        self.send_content(200, content, content_type)

    def show_admin_page(self, message=""):
        """מסך הניהול עם רשימת משתמשים אמיתית מתוך Linux."""

        session = self.get_session()

        if session is None:
            self.redirect("/login.html")
            return

        if session["username"] != "admin":
            self.send_message(403, "אין הרשאה לעמוד הזה")
            return

        try:
            page = (SITE_FOLDER / "admin.html").read_text(
                encoding="utf-8"
            )
            users = list_users()

        except OSError:
            self.send_message(
                500,
                "לא ניתן לטעון את עמוד הניהול או את המשתמשים.",
            )
            return

        rows = []

        for user in users:
            rows.append(
                "<tr>"
                f'<td dir="ltr">{escape(user["username"])}</td>'
                f'<td>{escape(user["roles"])}</td>'
                f'<td dir="ltr">{escape(user["groups"])}</td>'
                f'<td>{user["uid"]}</td>'
                "</tr>"
            )

        if not rows:
            rows.append(
                '<tr><td colspan="4">'
                "לא נמצאו משתמשים בקבוצות BIT."
                "</td></tr>"
            )

        # הודעה לאחר יצירה מוצלחת
        if not message:
            query = parse_qs(urlsplit(self.path).query)
            if query.get("created") == ["1"]:
                message = "המשתמש נוצר בהצלחה במערכת Linux."

        page = page.replace(
            "{{CSRF_TOKEN}}",
            session["csrf_token"],
        )
        page = page.replace("{{USER_ROWS}}", "".join(rows))
        page = page.replace(
            "{{PERMISSIONS_DETAILS}}",
            render_permissions(),
        )
        page = page.replace("{{MESSAGE}}", escape(message))

        self.send_content(
            200,
            page.encode("utf-8"),
            "text/html; charset=utf-8",
        )
    def do_GET(self):
        """GET: הצגת עמוד או תמונה."""

        path = urlsplit(self.path).path

        if path in ("/admin", "/admin.html"):
            self.show_admin_page()
            return

        if path in PUBLIC_FILES:
            filename, content_type = PUBLIC_FILES[path]
            self.send_public_file(filename, content_type)
            return

        self.send_message(404, "העמוד לא נמצא")

    def do_POST(self):
        """POST: התחברות, התנתקות ובהמשך יצירת משתמש."""

        path = urlsplit(self.path).path

        if path not in ("/login", "/logout", "/users/create"):
            self.send_message(404, "הפעולה לא נמצאה")
            return

        try:
            form = self.read_form()

        except (ValueError, UnicodeError):
            self.send_message(400, "הטופס שנשלח אינו תקין")
            return

        # ---------- התחברות ----------
        if path == "/login":
            username = form.get("username", "").strip()
            password = form.get("password", "")

            if len(username) > 32 or len(password) > 128:
                self.send_message(400, "פרטי ההתחברות ארוכים מדי")
                return

            if not valid_login(username, password):
                self.send_message(
                    401,
                    "שם המשתמש או הסיסמה שגויים. "
                    "חזרו לעמוד הקודם ונסו שוב.",
                )
                return

            # ביטול התחברות קודמת של אותו דפדפן
            old_token = self.get_session_token()

            with SESSION_LOCK:
                SESSIONS.pop(old_token, None)

            token = create_session()

            # Secure: העוגייה נשלחת רק דרך HTTPS.
            # יש לפתוח את האתר דרך כתובת הפורט של Codespaces.
            cookie = (
                f"{COOKIE_NAME}={token}; "
                f"Path=/; Max-Age={SESSION_SECONDS}; "
                "HttpOnly; SameSite=Strict; Secure"
            )

            self.redirect("/admin", cookie)
            return

        # ---------- בדיקת התחברות ----------
        session = self.get_session()

        if session is None:
            self.redirect("/login.html")
            return

        # בדיקת אסימון הגנה לפני פעולה שמשנה מצב
        submitted_token = form.get("csrf_token", "")

        if not hmac.compare_digest(
            submitted_token.encode("utf-8"),
            session["csrf_token"].encode("utf-8"),
        ):
            self.send_message(
                403,
                "הטופס אינו בתוקף. רעננו את עמוד הניהול.",
            )
            return

        # ---------- התנתקות ----------
        if path == "/logout":
            token = self.get_session_token()

            with SESSION_LOCK:
                SESSIONS.pop(token, None)

            cookie = (
                f"{COOKIE_NAME}=; Path=/; Max-Age=0; "
                "HttpOnly; SameSite=Strict; Secure"
            )

            self.redirect("/login.html", cookie)
            return

        # ---------- יצירת משתמש: בשלב הבא ----------
            # ---------- יצירת משתמש Linux ----------
        if path == "/users/create":
            if session["username"] != "admin":
                self.send_message(403, "אין הרשאה ליצור משתמשים")
                return

            username = form.get("username", "").strip()
            password = form.get("password", "")
            role = form.get("role", "")

            result = create_user(username, password, role)

            if not result["ok"]:
                self.show_admin_page(message=result["message"])
                return

            # מעבר לעמוד הניהול מחדש:
            # הרשימה תיקרא שוב מתוך Linux.
            # רענון הדף לא ישלח שוב את בקשת היצירה.
            self.redirect("/admin?created=1")
            return


# ==========================================
# 5. הפעלת השרת
# ==========================================

if __name__ == "__main__":
    server = ThreadingHTTPServer(("0.0.0.0", PORT), CafeHandler)

    print(f"BIT server is running on port {PORT}")
    print("Open the HTTPS address from the Codespaces Ports tab.")
    print("Press Ctrl+C to stop.")

    try:
        server.serve_forever()

    except KeyboardInterrupt:
        print("\nStopping BIT server...")

    finally:
        server.server_close()
