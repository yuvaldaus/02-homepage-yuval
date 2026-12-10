"""רכיב מוגן: אימות עובד ופעולות קבצים בזהות Linux שלו.
מותקן על ידי setup.sh; אין להפעיל את שרת האתר כולו עם sudo.
"""
import ctypes
import fcntl
import grp
import hashlib
import hmac
import json
import os
import pwd
import re
import stat
import sys
import time
from contextlib import contextmanager

CONFIG = '/usr/local/lib/bit-cafe/workspace.json'
ROLES = {'kitchen': 'מטבח', 'management': 'הנהלה', 'marketing': 'שיווק'}
MAX_TEXT = 65536
DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW


def account_for(username):
    if not isinstance(username, str) or not re.fullmatch(r'[a-z][a-z0-9_]{0,30}', username):
        raise PermissionError()
    user = pwd.getpwnam(username)
    if user.pw_uid == 0 or user.pw_shell != '/usr/sbin/nologin':
        raise PermissionError()
    groups = os.getgrouplist(username, user.pw_gid)
    roles = []
    for role in ROLES:
        try:
            if grp.getgrnam('bit_' + role).gr_gid in groups:
                roles.append(role)
        except KeyError:
            pass
    if not roles:
        raise PermissionError()
    return user, roles


def authenticate(username, password):
    """השוואה לגיבוב Linux. הגיבוב והסיסמה אינם יוצאים מהרכיב."""
    if not isinstance(password, str) or not 1 <= len(password) <= 128 or '\x00' in password:
        return {'ok': False, 'message': 'שם המשתמש או הסיסמה שגויים.'}
    try:
        user, roles = account_for(username)
        fields = None
        with open('/etc/shadow', encoding='utf-8') as source:
            for line in source:
                row = line.rstrip('\n').split(':')
                if row[0] == username:
                    fields = row
                    break
        if fields is None or len(fields) < 8:
            raise PermissionError()
        stored = fields[1]
        if not stored or stored.startswith(('!', '*')):
            raise PermissionError()
        today = int(time.time() // 86400)
        # מכבדים חשבון שפג תוקפו וסיסמה שפג תוקפה.
        if fields[7] and int(fields[7]) >= 0 and today >= int(fields[7]):
            raise PermissionError()
        if fields[2] == '0':
            raise PermissionError()
        if fields[2] and fields[4] and int(fields[4]) >= 0:
            if today >= int(fields[2]) + int(fields[4]):
                raise PermissionError()
        library = ctypes.CDLL('libcrypt.so.1')
        library.crypt.argtypes = [ctypes.c_char_p, ctypes.c_char_p]
        library.crypt.restype = ctypes.c_char_p
        candidate = library.crypt(password.encode(), stored.encode())
        if not candidate or not hmac.compare_digest(candidate, stored.encode()):
            raise PermissionError()
        return {'ok': True, 'username': user.pw_name, 'roles': roles}
    except (KeyError, PermissionError, ValueError):
        return {'ok': False, 'message': 'שם המשתמש או הסיסמה שגויים.'}


def component(name):
    if (not isinstance(name, str) or not 1 <= len(name.encode('utf-8')) <= 150
            or name.startswith('.') or name != name.strip()
            or not re.fullmatch(r'[\w .()\-]+', name, re.UNICODE)):
        raise ValueError('שם לא תקין. השתמשו באותיות, ספרות, רווחים, נקודה, מקף או קו תחתון.')
    return name


def path_parts(path):
    if not isinstance(path, str):
        raise ValueError('נתיב לא תקין.')
    parts = path.split('/')
    if not 1 <= len(parts) <= 16 or parts[0] not in ROLES:
        raise ValueError('הגישה מוגבלת לשלוש תיקיות המעבדה.')
    for name in parts:
        component(name)
    return parts


def configured_root():
    fd = os.open(CONFIG, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd, encoding='utf-8') as source:
        info = os.fstat(source.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022:
            raise RuntimeError('הגדרת תיקיית המעבדה אינה מוגנת. הריצו את ההתקנה.')
        data = json.loads(source.read(8192))
    root = data['root']
    if not isinstance(root, str) or not root.startswith('/'):
        raise ValueError('הגדרת תיקיית המעבדה אינה תקינה.')
    return root


@contextmanager
def directory_fd(root, parts):
    """פותחים רכיב אחר רכיב, ללא מעקב אחר קישורים סמליים."""
    fd = os.open('/', DIRECTORY)
    try:
        for name in root.strip('/').split('/') + list(parts):
            if not name or name in ('.', '..'):
                raise ValueError('נתיב לא תקין.')
            child = os.open(name, DIRECTORY, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


def regular_file(fd):
    info = os.fstat(fd)
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError('אפשר לפתוח רק קובץ רגיל שאינו קישור.')
    if info.st_size > MAX_TEXT:
        raise ValueError('ניתן לערוך קובצי טקסט בגודל עד 64KB.')
    return info


def read_text(fd):
    regular_file(fd)
    data = os.read(fd, MAX_TEXT + 1)
    if len(data) > MAX_TEXT or b'\x00' in data:
        raise ValueError('זה אינו קובץ טקסט נתמך בגודל עד 64KB.')
    try:
        content = data.decode('utf-8')
    except UnicodeError:
        raise ValueError('הסייר תומך בקובצי טקסט בקידוד UTF-8 בלבד.')
    return content, hashlib.sha256(data).hexdigest()


def file_action(root, request):
    """פונקציה זו מופעלת רק אחרי ירידה להרשאות העובד."""
    action = request.get('action')
    parts = path_parts(request.get('path'))
    if action in ('list', 'mkdir', 'create'):
        with directory_fd(root, parts) as parent:
            if action == 'list':
                entries = []
                for name in sorted(os.listdir(parent)):
                    try:
                        component(name)
                        info = os.stat(name, dir_fd=parent, follow_symlinks=False)
                    except (ValueError, FileNotFoundError):
                        continue
                    if stat.S_ISDIR(info.st_mode):
                        kind = 'directory'
                    elif stat.S_ISREG(info.st_mode) and info.st_nlink == 1:
                        kind = 'file'
                    else:
                        continue
                    entries.append({'name': name, 'kind': kind, 'uid': info.st_uid,
                                    'gid': info.st_gid, 'mode': stat.filemode(info.st_mode)})
                    if len(entries) >= 300:
                        break
                writable = os.access('.', os.W_OK | os.X_OK, dir_fd=parent, effective_ids=True)
                return {'ok': True, 'entries': entries, 'writable': writable,
                        'limited': len(entries) == 300}
            name = component(request.get('name'))
            path_parts('/'.join(parts + [name]))
            if action == 'mkdir':
                os.mkdir(name, 0o775, dir_fd=parent)
            else:
                data = text_bytes(request.get('content', ''))
                fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                             0o666, dir_fd=parent)
                with os.fdopen(fd, 'wb') as target:
                    target.write(data)
                    target.flush()
                    os.fsync(target.fileno())
            return {'ok': True, 'path': '/'.join(parts + [name])}
    if action not in ('read', 'save') or len(parts) < 2:
        raise ValueError('פעולה לא מוכרת.')
    with directory_fd(root, parts[:-1]) as parent:
        flags = os.O_RDONLY if action == 'read' else os.O_RDWR
        fd = os.open(parts[-1], flags | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
        try:
            regular_file(fd)
            fcntl.flock(fd, fcntl.LOCK_SH if action == 'read' else fcntl.LOCK_EX)
            content, revision = read_text(fd)
            if action == 'read':
                writable = os.access(parts[-1], os.W_OK, dir_fd=parent,
                                     effective_ids=True, follow_symlinks=False)
                return {'ok': True, 'content': content, 'revision': revision, 'writable': writable}
            data = text_bytes(request.get('content'))
            if request.get('revision') != revision:
                return {'ok': False, 'status': 409, 'message': 'הקובץ השתנה מאז שנפתח. הטקסט שלך נשמר בטופס; העתיקו אותו לפני טעינה מחדש.'}
            os.lseek(fd, 0, os.SEEK_SET)
            view = memoryview(data)
            while view:
                view = view[os.write(fd, view):]
            os.ftruncate(fd, len(data))
            os.fsync(fd)
            return {'ok': True, 'path': '/'.join(parts)}
        finally:
            os.close(fd)


def text_bytes(content):
    if not isinstance(content, str) or '\x00' in content:
        raise ValueError('תוכן הקובץ חייב להיות טקסט.')
    data = content.encode('utf-8')
    if len(data) > MAX_TEXT:
        raise ValueError('גודל הטקסט המרבי הוא 64KB.')
    return data


def main():
    if os.geteuid() != 0:
        raise RuntimeError('יש להפעיל את הרכיב באמצעות ההתקנה המוגנת.')
    if sys.argv[1:] == ['--check']:
        ctypes.CDLL('libcrypt.so.1')
        configured_root()
        return {'ok': True, 'message': 'רכיב ההתחברות והקבצים מוכן.'}
    if len(sys.argv) != 1:
        raise ValueError('ארגומנטים לא מוכרים.')
    raw = sys.stdin.buffer.read(262145)
    if len(raw) > 262144:
        raise ValueError('הבקשה גדולה מדי.')
    request = json.loads(raw)
    if not isinstance(request, dict):
        raise ValueError('בקשה לא תקינה.')
    username = request.get('username')
    if request.get('action') == 'authenticate':
        return authenticate(username, request.get('password'))
    user, roles = account_for(username)
    root = configured_root()
    # חשוב: תהליך האתר אינו מחליף זהות; רק התהליך הקצר הזה.
    os.initgroups(user.pw_name, user.pw_gid)
    os.setgid(user.pw_gid)
    os.setuid(user.pw_uid)
    os.umask(0o002)
    result = file_action(root, request)
    result.update(username=user.pw_name, uid=os.geteuid(), roles=roles)
    return result


if __name__ == '__main__':
    try:
        response = main()
    except (PermissionError, KeyError):
        response = {'ok': False, 'status': 403, 'message': 'Linux חסם את הפעולה: אין הרשאה מתאימה.'}
    except FileExistsError:
        response = {'ok': False, 'status': 409, 'message': 'כבר קיים פריט בשם הזה. בחרו שם אחר.'}
    except FileNotFoundError:
        response = {'ok': False, 'status': 404, 'message': 'הקובץ, התיקייה או הגדרת המעבדה לא נמצאו.'}
    except (ValueError, RuntimeError) as error:
        response = {'ok': False, 'status': 400, 'message': str(error)}
    except Exception:
        response = {'ok': False, 'status': 500, 'message': 'פעולת Linux נכשלה. בדקו את ההתקנה והנתיב.'}
    print(json.dumps(response, ensure_ascii=False))
    sys.exit(0 if response.get('ok') else 1)
