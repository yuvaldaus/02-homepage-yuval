# ==========================================
# שרת האתר של קפה BIT
# הפעלה: python3 site/server.py
# עצירה: Ctrl+C
# ==========================================

from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlsplit


# 1. הגדרות
# תיקיית האתר נקבעת לפי המיקום של הקובץ הזה.
SITE_FOLDER = Path(__file__).resolve().parent
PORT = 8080


# 2. קבצים שמותר להציג דרך הדפדפן
# רק קבצים ברשימה הזאת יהיו נגישים.
# קובצי Python ונתוני משתמשים אינם ברשימה.
PUBLIC_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/cafe.png": ("cafe.png", "image/png"),
    "/cafe.jpg": ("cafe.jpg", "image/jpeg"),
    "/login.html": ("login.html", "text/html; charset=utf-8"),
}


# 3. טיפול בבקשות שמגיעות מהדפדפן
class CafeHandler(BaseHTTPRequestHandler):

    def send_content(self, status, content, content_type):
        """שליחת תשובה לדפדפן: קוד מצב, כותרות ותוכן."""

        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))

        # בזמן הלימוד נרצה לראות שינויים מיד לאחר רענון.
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()

        self.wfile.write(content)

    def send_message(self, status, message):
        """שליחת הודעת טקסט בעברית."""

        self.send_content(
            status,
            message.encode("utf-8"),
            "text/plain; charset=utf-8",
        )

    def do_GET(self):
        """GET: הדפדפן מבקש לקרוא עמוד או תמונה."""

        # לדוגמה: מתוך /index.html?test=1 נלקח רק /index.html
        requested_path = urlsplit(self.path).path

        # אם הכתובת אינה ברשימת הקבצים המותרים, לא מגישים אותה.
        if requested_path not in PUBLIC_FILES:
            self.send_message(404, "העמוד לא נמצא")
            return

        filename, content_type = PUBLIC_FILES[requested_path]
        file_path = SITE_FOLDER / filename

        try:
            content = file_path.read_bytes()

        except FileNotFoundError:
            self.send_message(404, "הקובץ לא נמצא בתיקיית האתר")
            return

        except PermissionError:
            self.send_message(403, "אין לשרת הרשאת קריאה לקובץ")
            return

        except OSError:
            self.send_message(500, "אירעה שגיאה בקריאת הקובץ")
            return

        self.send_content(200, content, content_type)

    def do_POST(self):
        """POST: בהמשך נטפל כאן בהתחברות וביצירת משתמשים."""

        self.send_message(501, "הפעולה עדיין אינה ממומשת")


# 4. הפעלת השרת
if __name__ == "__main__":

    server = ThreadingHTTPServer(("0.0.0.0", PORT), CafeHandler)

    print(f"BIT server is running on port {PORT}")
    print(f"Site folder: {SITE_FOLDER}")
    print("Press Ctrl+C to stop.")

    try:
        server.serve_forever()

    except KeyboardInterrupt:
        print("\nStopping BIT server...")

    finally:
        server.server_close()
