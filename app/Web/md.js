/* Minimal Markdown → HTML for assistant replies. Everything is HTML-escaped first; only a small,
   safe subset is turned back into markup (fenced code, inline code, bold, headings, lists, quotes,
   tables, rules). Links render as underlined text, never as navigable anchors. */
(function () {
  'use strict';
  const ESC = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ESC[c]);
  const COPY = '<svg class="ic s"><use href="#i-copy"/></svg>';

  function inline(s) {
    const codes = [];
    let t = s.replace(/`([^`\n]+)`/g, (_, c) => { codes.push(c); return '\u0000' + (codes.length - 1) + '\u0000'; });
    t = esc(t);
    t = t.replace(/\*\*([^*\n]+?)\*\*/g, '<b>$1</b>');
    t = t.replace(/\[([^\]\n]+)\]\((?:[^)\s]+)\)/g, '<u>$1</u>');
    return t.replace(/\u0000(\d+)\u0000/g, (_, i) => '<code>' + esc(codes[+i]) + '</code>');
  }

  function codeBlock(lang, code) {
    return '<div class="code"><div class="ch">' + esc(lang || '代码') +
      '<button data-act="copycode">' + COPY + '复制</button></div><pre>' + esc(code) + '</pre></div>';
  }

  function cells(l) {
    let s = l.trim();
    if (s.startsWith('|')) s = s.slice(1);
    if (s.endsWith('|')) s = s.slice(0, -1);
    return s.split('|').map((c) => c.trim());
  }

  const LIST = /^\s*([-*+]|\d+[.)])\s+/;
  const SEP = /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/;

  function md(src) {
    const lines = String(src || '').replace(/\r\n?/g, '\n').replace(/\u0000/g, '').split('\n');
    const out = [];
    let para = [];
    const flush = () => { if (para.length) { out.push('<p>' + para.map(inline).join('<br>') + '</p>'); para = []; } };
    let i = 0;
    while (i < lines.length) {
      const l = lines[i];
      const fence = l.match(/^\s*(`{3,}|~{3,})\s*([\w.+#-]*)/);
      if (fence) {
        flush();
        const mark = fence[1].slice(0, 3), buf = [];
        i++;
        while (i < lines.length && !lines[i].trim().startsWith(mark)) buf.push(lines[i++]);
        i++;
        out.push(codeBlock(fence[2], buf.join('\n')));
        continue;
      }
      if (!l.trim()) { flush(); i++; continue; }
      let m = l.match(/^(#{1,6})\s+(.*)$/);
      if (m) {
        flush();
        const n = Math.min(m[1].length + 1, 4);
        out.push('<h' + n + '>' + inline(m[2].replace(/\s*#+\s*$/, '')) + '</h' + n + '>');
        i++;
        continue;
      }
      if (/^\s*([-*_])(\s*\1){2,}\s*$/.test(l)) { flush(); out.push('<hr>'); i++; continue; }
      if (/^\s*>/.test(l)) {
        flush();
        const buf = [];
        while (i < lines.length && /^\s*>/.test(lines[i])) buf.push(lines[i++].replace(/^\s*>\s?/, ''));
        out.push('<blockquote>' + buf.map(inline).join('<br>') + '</blockquote>');
        continue;
      }
      if (LIST.test(l)) {
        flush();
        const ordered = /^\s*\d+[.)]\s+/.test(l), items = [];
        while (i < lines.length && LIST.test(lines[i])) {
          let t = lines[i++].replace(LIST, '');
          while (i < lines.length && lines[i].trim() && /^\s{2,}\S/.test(lines[i]) && !LIST.test(lines[i])) t += '\n' + lines[i++].trim();
          items.push(t);
        }
        const tag = ordered ? 'ol' : 'ul';
        out.push('<' + tag + '>' + items.map((t) => '<li>' + t.split('\n').map(inline).join('<br>') + '</li>').join('') + '</' + tag + '>');
        continue;
      }
      if (l.includes('|') && i + 1 < lines.length && SEP.test(lines[i + 1])) {
        flush();
        const head = cells(l), rows = [];
        i += 2;
        while (i < lines.length && lines[i].includes('|') && lines[i].trim()) rows.push(cells(lines[i++]));
        out.push('<table><thead><tr>' + head.map((c) => '<th>' + inline(c) + '</th>').join('') + '</tr></thead><tbody>' +
          rows.map((r) => '<tr>' + r.map((c) => '<td>' + inline(c) + '</td>').join('') + '</tr>').join('') + '</tbody></table>');
        continue;
      }
      para.push(l);
      i++;
    }
    flush();
    return out.join('');
  }

  window.BATON_MD = md;
})();
