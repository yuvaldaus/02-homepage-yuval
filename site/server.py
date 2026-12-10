# ==========================================
# שרת קפה BIT
# שלב נוכחי: התחברות admin והתנתקות
# הפעלה משורש המאגר: python3 site/server.py
# ==========================================

from html import escape
from user_service import list_users, create_user
from permissions_service import render_permissions
from html_sanitizer import clean_html, is_html
from workspace_service import call_access, render_workspace, workspace_url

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
    "/rich_editor.css": ("rich_editor.css", "text/css; charset=utf-8"),
    "/rich_editor.js": ("rich_editor.js", "text/javascript; charset=utf-8"),
    "/workspace.css": ("workspace.css", "text/css; charset=utf-8"),
    "/admin.css": ("admin.css", "text/css; charset=utf-8"),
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


def create_session(username="admin", roles=None):
    """יצירת התחברות חדשה ואסימון הגנה לטפסים."""

    token = secrets.token_urlsafe(32)

    session = {
        "username": username,
        "roles": roles or [],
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

        if length <= 0 or length > 262144:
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

    def show_admin_page(self, message="", active_tab=None):
        """מסך הניהול עם רשימת משתמשים אמיתית מתוך Linux."""

        session = self.get_session()

        if session is None:
            self.redirect("/login.html")
            return

        if session["username"] != "admin":
            self.send_message(403, "אין הרשאה לעמוד הזה")
            return

        # רק ארבע הכרטיסיות המוכרות מותרות.
        tabs = {
            "permissions": "הרשאות",
            "linux": "LINUX",
            "users": "משתמשים",
            "new": "משתמש חדש",
        }
        query = parse_qs(urlsplit(self.path).query)
        selected = active_tab or query.get("tab", ["permissions"])[0]
        if selected not in tabs:
            selected = "permissions"

        # הודעת הצלחה חד-פעמית נשמרת בהתחברות, לא בכתובת.
        created_user = None
        if selected == "users":
            with SESSION_LOCK:
                current = SESSIONS.get(self.get_session_token())
                if current is not None:
                    created_user = current.pop("created_user", None)
            if created_user and not message:
                message = f"המשתמש {created_user} נוצר בהצלחה במערכת Linux."

        try:
            page = (SITE_FOLDER / "admin.html").read_text(
                encoding="utf-8"
            )
            users = list_users() if selected == "users" else []

        except OSError:
            self.send_message(
                500,
                "לא ניתן לטעון את עמוד הניהול או את המשתמשים.",
            )
            return

        rows = []

        for user in users:
            row_class = ' class="user-created"' if user["username"] == created_user else ""
            rows.append(
                f"<tr{row_class}>"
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

        page = page.replace(
            "{{CSRF_TOKEN}}",
            session["csrf_token"],
        )
        page = page.replace("{{USER_ROWS}}", "".join(rows))
        page = page.replace(
            "{{PERMISSIONS_DETAILS}}",
            render_permissions() if selected == "linux" else "",
        )
        page = page.replace("{{MESSAGE}}", escape(message))
        page = page.replace("{{MESSAGE_HIDDEN}}", "" if message else "hidden")
        page = page.replace("{{PAGE_TITLE}}", tabs[selected])
        for tab in tabs:
            page = page.replace("{{SHOW_" + tab.upper() + "}}",
                                "" if tab == selected else "hidden")
            page = page.replace("{{NAV_" + tab.upper() + "}}",
                                'aria-current="page"' if tab == selected else "")

        self.send_content(
            200,
            page.encode("utf-8"),
            "text/html; charset=utf-8",
        )
    def show_workspace(self, message="", selected_path=None, file_view=None, draft=None):
        """מסך עובדים; גישה לקבצים נבדקת שוב על ידי Linux בכל פעולה."""
        session = self.get_session()
        if session is None:
            self.redirect("/login.html")
            return
        if session["username"] == "admin":
            self.redirect("/admin")
            return
        query = parse_qs(urlsplit(self.path).query)
        roles = session.get("roles", [])
        default_path = roles[0] if roles else "kitchen"
        selected_path = selected_path if selected_path is not None else query.get("path", [default_path])[0]
        file_view = file_view if file_view is not None else query.get("view") == ["file"]
        if not message:
            with SESSION_LOCK:
                current = SESSIONS.get(self.get_session_token())
                if current is not None:
                    message = current.pop("file_message", "")
        try:
            page, status = render_workspace(session, selected_path, file_view, message, draft)
        except OSError:
            self.send_message(500, "קובץ תצוגת סביבת העבודה חסר. בדקו שהועתקו כל הקבצים.")
            return
        self.send_content(status, page.encode("utf-8"), "text/html; charset=utf-8")

    def do_GET(self):
        """GET: הצגת עמוד או תמונה."""

        path = urlsplit(self.path).path

        if path == "/workspace":
            self.show_workspace()
            return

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

        if path not in ("/login", "/logout", "/users/create", "/files/mkdir", "/files/create", "/files/save"):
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

            if username == "admin":
                authentication = {"ok": valid_login(username, password), "roles": []}
            else:
                authentication = call_access(username, "authenticate", password=password)
            if not authentication.get("ok") and authentication.get("status") in (500, 503, 504):
                self.send_message(503, authentication["message"])
                return
            if not authentication.get("ok"):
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

            token = create_session(username, authentication.get("roles", []))

            # Secure: העוגייה נשלחת רק דרך HTTPS.
            # יש לפתוח את האתר דרך כתובת הפורט של Codespaces.
            cookie = (
                f"{COOKIE_NAME}={token}; "
                f"Path=/; Max-Age={SESSION_SECONDS}; "
                "HttpOnly; SameSite=Strict; Secure"
            )

            self.redirect("/admin" if username == "admin" else "/workspace", cookie)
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

        # זהות הפעולה מגיעה מההתחברות בלבד, ולא מהטופס.
        if path.startswith("/files/"):
            if session["username"] == "admin":
                self.send_message(403, "פעולות קבצים דורשות כניסה בחשבון עובד Linux.")
                return
            action = path.rsplit("/", 1)[1]
            selected_path = form.get("path", "")
            # מסננים HTML בצד השרת גם כשבקשה נשלחה ללא העורך.
            file_content = form.get("content", "")
            target = form.get("name", "") if action == "create" else selected_path
            if action in ("create", "save") and is_html(target):
                file_content = clean_html(file_content)
            result = call_access(
                session["username"], action, path=selected_path,
                name=form.get("name", ""), content=file_content,
                revision=form.get("revision", ""),
            )
            if not result.get("ok"):
                draft = form if action in ("save", "create") else None
                self.show_workspace(result.get("message", "הפעולה נכשלה."),
                                    selected_path, action == "save", draft)
                return
            verb = "התיקייה נוצרה" if action == "mkdir" else "הקובץ נשמר"
            with SESSION_LOCK:
                current = SESSIONS.get(self.get_session_token())
                if current is not None:
                    current["file_message"] = (
                        f"{verb}: {result['path']} · "
                        f"משתמש Linux: {result['username']} · UID {result['uid']}"
                    )
            self.redirect(workspace_url(result["path"], action != "mkdir"))
            return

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
                self.show_admin_page(message=result["message"], active_tab="new")
                return

            # מעבר לעמוד הניהול מחדש:
            # הרשימה תיקרא שוב מתוך Linux.
            # רענון הדף לא ישלח שוב את בקשת היצירה.
            with SESSION_LOCK:
                current = SESSIONS.get(self.get_session_token())
                if current is not None:
                    current["created_user"] = username
            self.redirect("/admin?tab=users")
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



