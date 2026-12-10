"""הקשר בין מסכי העובדים לרכיב Linux המוגן."""
import json
import re
import subprocess
from html import escape
from pathlib import Path
from urllib.parse import urlencode
from html_sanitizer import clean_html, is_html

HELPER = '/usr/local/lib/bit-cafe/linux_access.py'
LABELS = {'kitchen': 'מטבח', 'management': 'הנהלה', 'marketing': 'שיווק'}


def call_access(username, action, **fields):
    request = dict(fields, username=username, action=action)
    try:
        result = subprocess.run(
            ['sudo', '-n', '/usr/bin/python3', '-I', HELPER],
            input=json.dumps(request, ensure_ascii=False),
            text=True, capture_output=True, timeout=15,
        )
        data = json.loads(result.stdout)
        if isinstance(data, dict) and isinstance(data.get('ok'), bool):
            if result.returncode == 0 or not data['ok']:
                return data
    except subprocess.TimeoutExpired:
        return {'ok': False, 'status': 504, 'message': 'הפעולה ארכה יותר מדי זמן. רעננו ובדקו את התוצאה לפני ניסיון נוסף.'}
    except (OSError, ValueError, UnicodeError):
        pass
    return {'ok': False, 'status': 503, 'message': 'רכיב Linux אינו זמין. יש להריץ bash site/install_access.sh מתוך שורש המאגר.'}


def workspace_url(path, file=False):
    return '/workspace?' + urlencode({'path': path, 'view': 'file' if file else 'directory'})


def hidden(name, value):
    return f'<input type="hidden" name="{name}" value="{escape(value, quote=True)}">'


def action_form(action, path, csrf):
    return (f'<form action="/files/{action}" method="post">'
            + hidden('path', path) + hidden('csrf_token', csrf))


def render_workspace(session, path, is_file=False, message='', draft=None):
    username = session['username']
    csrf = session['csrf_token']
    result = call_access(username, 'read' if is_file else 'list', path=path)
    content = []
    if result.get('ok'):
        content.append(f'<p class="identity">הפעולה בוצעה בזהות Linux: <b>{escape(username)}</b> · UID {int(result["uid"])}</p>')
    if '/' in path:
        parent = path.rsplit('/', 1)[0]
        content.append(f'<a class="refresh-button" href="{escape(workspace_url(parent))}">חזרה לתיקייה שמעל</a>')
    if not result.get('ok'):
        content.append(f'<p class="notice" role="alert">{escape(result.get("message", "הפעולה נכשלה."))}</p>')
        if draft is not None:
            content.append('<h2>הטקסט שהזנת — להעתקה</h2><textarea readonly aria-label="טיוטה להעתקה">'
                           + escape(draft.get('content', '')) + '</textarea>')
    elif is_file:
        editable = result['writable']
        content.append('<h2>תוכן הקובץ</h2>')
        if editable:
            content.append(action_form('save', path, csrf))
            content.append(hidden('revision', draft.get('revision', '') if draft is not None else result['revision']))
        text = draft.get('content', '') if draft is not None else result['content']
        readonly = '' if editable else ' readonly'
        rich = is_html(path)
        if rich:
            text = clean_html(text)
        kind = "מסמך HTML מעוצב" if rich else "קובץ טקסט"
        content.append(f'<p class="access-label">{kind} · עד 64KB · {"קריאה וכתיבה" if editable else "קריאה בלבד"}</p>')
        if rich and not editable:
            content.append(f'<article class="rich-document" dir="rtl" aria-label="תוכן המסמך">{text}</article>')
        else:
            rich_attribute = ' data-rich-editor' if rich else ''
            content.append('<label for="file-content">תוכן הקובץ</label>'
                           f'<textarea id="file-content" name="content" dir="auto"{readonly}{rich_attribute}>{escape(text)}</textarea>')
            if rich:
                content.append('<p class="rich-help">כותרות, הדגשות ורשימות נשמרות בקובץ HTML. הדבקה ממקור חיצוני מוכנסת כטקסט פשוט.</p>')
        if editable:
            content.append('<button type="submit">שמירת הקובץ</button></form>')
        content.append(f'<p><a href="{escape(workspace_url(path, True))}">טעינת הקובץ מחדש (מבטלת טקסט שלא נשמר)</a></p>')
    else:
        content.append(f'<p class="access-label">{"קריאה ויצירה בתיקייה" if result["writable"] else "קריאה בלבד בתיקייה"}</p>')
        content.append('<div class="permissions-scroll"><table class="users-table"><thead><tr><th>שם</th><th>סוג</th><th>UID</th><th>GID</th><th>הרשאות</th></tr></thead><tbody>')
        for item in result['entries']:
            link = workspace_url(path + '/' + item['name'], item['kind'] == 'file')
            kind = 'תיקייה' if item['kind'] == 'directory' else 'קובץ'
            content.append(f'<tr><td><a href="{escape(link)}">{escape(item["name"])}</a></td>'
                           f'<td>{kind}</td><td>{int(item["uid"])}</td><td>{int(item["gid"])}</td>'
                           f'<td><code dir="ltr">{escape(item["mode"])}</code></td></tr>')
        if not result['entries']:
            content.append('<tr><td colspan="5">התיקייה ריקה.</td></tr>')
        content.append('</tbody></table></div>')
        if result.get('limited'):
            content.append('<p>מוצגים עד 300 פריטים.</p>')
        if result['writable']:
            content.append('<details class="rich-new"><summary>מסמך מעוצב חדש — HTML</summary>')
            content.append(action_form('create', path, csrf))
            content.append('<label for="rich-name">שם המסמך (סיומת .html)</label>'
                           '<input id="rich-name" name="name" placeholder="recipe.html" dir="auto" maxlength="100" pattern=".+\\.[hH][tT][mM][lL]" required>')
            content.append('<label for="rich-new-content">תוכן המסמך</label>'
                           '<textarea id="rich-new-content" name="content" data-rich-editor></textarea>'
                           '<button type="submit">יצירת מסמך מעוצב</button></form></details>')
            content.append('<div class="creation-grid"><section><h2>תיקייה חדשה</h2>')
            content.append(action_form('mkdir', path, csrf))
            content.append('<label for="folder-name">שם התיקייה</label><input id="folder-name" name="name" maxlength="100" required><button>יצירת תיקייה</button></form></section>')
            content.append('<section><h2>קובץ טקסט חדש</h2>')
            content.append(action_form('create', path, csrf))
            content.append('<label for="file-name">שם הקובץ, למשל recipe.txt</label><input id="file-name" name="name" maxlength="100" required>')
            content.append('<label for="new-content">תוכן התחלתי</label><textarea id="new-content" name="content" dir="auto"></textarea><button>יצירת קובץ</button></form></section></div>')
        if draft is not None:
            content.append('<h2>תוכן הקובץ שלא נוצר — להעתקה</h2><textarea readonly aria-label="טיוטה להעתקה">'
                           + escape(draft.get('content', '')) + '</textarea>')
    nav = []
    for folder, label in LABELS.items():
        active = ' aria-current="page"' if path.split('/')[0] == folder else ''
        nav.append(f'<a href="{escape(workspace_url(folder))}"{active}>{label}</a>')
    roles = result.get('roles', session.get('roles', []))
    values = {
        'USERNAME': escape(username), 'ROLES': escape(' / '.join(LABELS[r] for r in roles if r in LABELS)),
        'CSRF_TOKEN': escape(csrf), 'NAV': ''.join(nav), 'PATH': escape(path),
        'CONTENT': ''.join(content), 'MESSAGE': escape(message),
        'MESSAGE_HIDDEN': '' if message else 'hidden',
        'REFRESH': escape(workspace_url(path, is_file)),
    }
    template = Path(__file__).with_name('workspace.html').read_text(encoding='utf-8')
    # מעבר אחד בלבד: תוכן קובץ עם {{סימונים}} נשאר תוכן ולא תבנית.
    page = re.sub(r'\{\{([A-Z_]+)\}\}', lambda m: values[m[1]], template)
    return page, result.get('status', 200) if not result.get('ok') else 200

