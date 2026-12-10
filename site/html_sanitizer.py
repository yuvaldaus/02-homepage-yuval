"""פורמט HTML מצומצם למסמכי המעבדה; ללא סקריפטים, תמונות או סגנונות חופשיים."""
from html import escape
from html.parser import HTMLParser
from urllib.parse import urlsplit

ALLOWED = {'p', 'div', 'span', 'br', 'h1', 'h2', 'h3', 'strong', 'b', 'em', 'i',
           'u', 's', 'ul', 'ol', 'li', 'blockquote', 'a'}
BLOCKED = {'script', 'style', 'iframe', 'object', 'embed', 'svg', 'math',
           'template', 'noscript', 'textarea', 'xmp', 'plaintext'}


def safe_link(value):
    if not isinstance(value, str) or any(ord(c) <= 32 or ord(c) == 127 for c in value):
        return None
    try:
        url = urlsplit(value)
        if url.scheme.lower() in ('http', 'https') and url.hostname and not url.username and not url.password:
            return value
    except ValueError:
        pass
    return None


class DocumentCleaner(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.output = []
        self.stack = []
        self.blocked = []

    def handle_starttag(self, tag, attrs):
        if self.blocked:
            if tag in BLOCKED:
                self.blocked.append(tag)
            return
        if tag in BLOCKED:
            self.blocked.append(tag)
            return
        if tag not in ALLOWED:
            return
        attributes = dict(attrs)
        kept = []
        # רק ערכים מוכרים — לא מעבירים CSS שהוזן על ידי המשתמש.
        align = attributes.get('align', '')
        for declaration in (attributes.get('style') or '').split(';'):
            key, sep, value = declaration.partition(':')
            if sep and key.strip().lower() == 'text-align':
                align = value.strip().lower()
        if align in ('right', 'left', 'center'):
            kept.append(f'style="text-align: {align}"')
        direction = attributes.get('dir')
        if direction in ('rtl', 'ltr', 'auto'):
            kept.append(f'dir="{direction}"')
        if tag == 'a':
            href = safe_link(attributes.get('href'))
            if href:
                kept.append(f'href="{escape(href, quote=True)}"')
                kept.append('target="_blank" rel="noopener noreferrer"')
        self.output.append('<' + tag + (' ' + ' '.join(kept) if kept else '') + '>')
        if tag != 'br':
            self.stack.append(tag)

    def handle_endtag(self, tag):
        if self.blocked:
            if tag == self.blocked[-1]:
                self.blocked.pop()
            return
        if tag in self.stack:
            while self.stack:
                opened = self.stack.pop()
                self.output.append(f'</{opened}>')
                if opened == tag:
                    break

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag != 'br':
            self.handle_endtag(tag)

    def handle_data(self, data):
        if not self.blocked:
            self.output.append(escape(data))

    def finish(self):
        self.close()
        while self.stack:
            self.output.append(f'</{self.stack.pop()}>')
        return ''.join(self.output)


def clean_html(source):
    cleaner = DocumentCleaner()
    cleaner.feed(source)
    return cleaner.finish()


def is_html(path):
    return isinstance(path, str) and path.lower().endswith(('.html', '.htm'))
