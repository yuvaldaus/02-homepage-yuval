/* עורך קל ללא שירות חיצוני. השרת מסנן HTML לפני הצגה ושמירה. */
(() => {
  'use strict';
  const editors = [];
  document.querySelectorAll('textarea[data-rich-editor]').forEach((source, index) => {
    // במקרה דפדפן ללא תמיכה נשארת תיבת HTML רגילה, ללא אובדן תוכן.
    if (typeof document.execCommand !== 'function') return;
    const form = source.form;
    if (!form) return;
    const shell = document.createElement('div');
    shell.className = 'rich-shell';
    const toolbar = document.createElement('div');
    toolbar.className = 'rich-toolbar';
    toolbar.setAttribute('role', 'group');
    toolbar.setAttribute('aria-label', 'כלי עיצוב הטקסט');
    const area = document.createElement('div');
    area.className = 'rich-document rich-editable';
    area.contentEditable = 'true';
    area.id = 'rich-editor-' + index;
    area.dir = 'rtl';
    area.setAttribute('role', 'textbox');
    area.setAttribute('aria-multiline', 'true');
    area.setAttribute('aria-label', 'תוכן המסמך המעוצב');
    area.innerHTML = source.value; // תוכן זה סונן בשרת.
    const status = document.createElement('p');
    status.className = 'rich-status';
    status.setAttribute('role', 'status');
    shell.append(toolbar, area, status);
    source.before(shell);
    source.hidden = true;
    source.required = false;
    const oldLabel = document.querySelector('label[for="' + source.id + '"]');
    if (oldLabel) oldLabel.htmlFor = area.id;
    let initial = area.innerHTML;
    let savedRange = null;
    let submitting = false;
    function inside(range) { return area.contains(range.commonAncestorContainer); }
    function remember() {
      const selection = window.getSelection();
      if (selection.rangeCount && inside(selection.getRangeAt(0))) savedRange = selection.getRangeAt(0).cloneRange();
    }
    function restore() {
      area.focus();
      const selection = window.getSelection();
      if (savedRange && inside(savedRange)) {
        selection.removeAllRanges(); selection.addRange(savedRange);
      }
    }
    function sync() {
      source.value = area.innerHTML;
      const bytes = new TextEncoder().encode(source.value).length;
      const dirty = source.value !== initial;
      status.textContent = (dirty ? 'יש שינויים שלא נשמרו' : 'לא בוצעו שינויים') + ' · ' + (bytes / 1024).toFixed(1) + ' / 64 KB';
      status.classList.toggle('rich-over-limit', bytes > 65536);
      buttons.forEach(({button, command}) => {
        if (['bold', 'italic', 'underline'].includes(command)) {
          try { button.setAttribute('aria-pressed', String(document.queryCommandState(command))); } catch (_) {}
        }
      });
    }
    const buttons = [];
    function run(command, value = null) {
      restore();
      try { document.execCommand('styleWithCSS', false, false); document.execCommand(command, false, value); }
      catch (_) { status.textContent = 'הפעולה אינה נתמכת בדפדפן הזה.'; }
      remember(); sync();
    }
    function addButton(label, symbol, command, handler) {
      const button = document.createElement('button');
      button.type = 'button'; button.title = label;
      button.setAttribute('aria-label', label); button.textContent = symbol;
      if (['bold', 'italic', 'underline'].includes(command)) button.setAttribute('aria-pressed', 'false');
      button.addEventListener('mousedown', event => event.preventDefault());
      button.addEventListener('click', handler || (() => run(command)));
      toolbar.append(button); buttons.push({button, command});
      return button;
    }
    addButton('ביטול פעולה', '↶', 'undo');
    addButton('ביצוע מחדש', '↷', 'redo');
    addButton('מודגש', 'B', 'bold').classList.add('tool-bold');
    addButton('נטוי', 'I', 'italic').classList.add('tool-italic');
    addButton('קו תחתון', 'U', 'underline').classList.add('tool-underline');
    const format = document.createElement('select');
    format.setAttribute('aria-label', 'סגנון פסקה');
    [['p','טקסט רגיל'],['h1','כותרת ראשית'],['h2','כותרת משנה'],['h3','כותרת קטנה']].forEach(([value,label]) => {
      const option = document.createElement('option'); option.value=value; option.textContent=label; format.append(option);
    });
    format.addEventListener('change', () => run('formatBlock', format.value));
    toolbar.append(format);
    addButton('יישור לימין', '⇥', 'justifyRight');
    addButton('יישור למרכז', '≡', 'justifyCenter');
    addButton('יישור לשמאל', '⇤', 'justifyLeft');
    addButton('רשימת תבליטים', '• ≡', 'insertUnorderedList');
    addButton('רשימה ממוספרת', '1. ≡', 'insertOrderedList');
    addButton('הוספת קישור', '🔗', 'createLink', () => {
      restore(); remember();
      if (!window.getSelection().toString()) { status.textContent = 'סמנו את הטקסט שתרצו להפוך לקישור.'; return; }
      const value = window.prompt('כתובת קישור מלאה שמתחילה ב־https://');
      if (value === null) return;
      try {
        const url = new URL(value);
        if (!['https:','http:'].includes(url.protocol) || url.username || url.password) throw new Error();
        run('createLink', url.href);
      } catch (_) { status.textContent = 'יש להזין כתובת HTTP או HTTPS תקינה.'; }
    });
    addButton('הסרת קישור', '⛓', 'unlink');
    // הדבקה כטקסט בלבד: מונעת הכנסת עיצוב פעיל ממקור חיצוני.
    area.addEventListener('paste', event => {
      event.preventDefault();
      const text = event.clipboardData.getData('text/plain');
      document.execCommand('insertText', false, text);
      remember(); sync();
    });
    area.addEventListener('drop', event => event.preventDefault());
    area.addEventListener('click', event => { if (event.target.closest('a')) event.preventDefault(); });
    area.addEventListener('input', () => { remember(); sync(); });
    area.addEventListener('keyup', remember);
    area.addEventListener('mouseup', remember);
    area.addEventListener('blur', remember);
    document.addEventListener('selectionchange', () => { remember(); });
    form.addEventListener('submit', event => {
      sync();
      if (new TextEncoder().encode(source.value).length > 65536) {
        event.preventDefault(); status.textContent = 'המסמך גדול מ־64KB. קצרו את התוכן לפני שמירה.'; area.focus(); return;
      }
      submitting = true;
    });
    editors.push(() => !submitting && area.innerHTML !== initial);
    sync();
  });
  window.addEventListener('beforeunload', event => {
    if (editors.some(isDirty => isDirty())) { event.preventDefault(); event.returnValue = ''; }
  });
})();
