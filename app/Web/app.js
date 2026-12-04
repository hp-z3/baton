/* Baton UI (v3 "paper"). Plain JS, no build step. All data comes from the Python engine via
   BATON_BRIDGE; every value rendered into HTML goes through esc(). */
(function () {
  'use strict';
  const B = window.BATON_BRIDGE;
  const md = window.BATON_MD;

  // Agents come from the engine's plugin list, read at boot (setPlugins). Nothing here names an agent.
  let AGENTS = [];   // enabled plugin ids, in plugin order
  let WRITABLE = []; // enabled plugin ids that can receive a handoff
  const PLUG = {};   // every plugin id -> manifest (name, color, aliases, native, backup, ...)
  const NAME = {}, COLOR = {}, ALIAS = {}, ICON = {};
  const WEEK = ['周日', '周一', '周二', '周三', '周四', '周五', '周六'];
  const DAY = 864e5;
  const STEPS = ['read', 'backup', 'write', 'verify'];
  const STEP_NAME = { read: '读取', backup: '备份', write: '写入', verify: '校验' };
  const STEP_ICON = { read: 'doc', backup: 'shield', write: 'pen', verify: 'eye' };
  const STEP_W = { read: 15, backup: 35, write: 30, verify: 20 };
  const CHUNK = 25;

  const S = {
    byAgent: {}, status: {}, errors: {}, sessions: [], byKey: new Map(),
    history: [], relayFrom: new Map(), relayTo: new Map(),
    view: 'home', lib: 'active', older: false, agent: null, dir: null, sort: 'updated', layout: 'grid', focus: null,
    r: null, target: null, mode: 'native', cwd: '', cwdEdit: false,
    job: null, pal: null, menu: null, drag: null, toastAction: null, booted: false,
  };

  // ---------------------------------------------------------------- utils
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));
  const ESC = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
  const esc = (v) => String(v == null ? '' : v).replace(/[&<>"']/g, (c) => ESC[c]);
  const ic = (n, c = '') => `<svg class="ic ${c}"><use href="#i-${n}"/></svg>`;
  const av = (a) => `<img src="${esc(ICON[a] || '')}" alt="" draggable="false">`;
  const nativeOK = (a) => !!(PLUG[a] && PLUG[a].native);
  const quitReq = (a) => !!(PLUG[a] && PLUG[a].quit_required);
  const noBackup = (a) => !!(PLUG[a] && PLUG[a].backup === 'none');
  const resumeCmd = (a, id) => ((PLUG[a] && PLUG[a].resume_command) || '').replace('{id}', id);
  const effMode = (dst, mode) => (nativeOK(dst) ? mode : 'inject');
  const K = (src, id) => src + ':' + id;
  const keyOf = (s) => K(s.source, s.session_id);
  const pad = (n) => String(n).padStart(2, '0');
  const HOME_RE = /^\/Users\/[^/]+/;
  const shortPath = (p) => (p || '').replace(HOME_RE, '~');
  function tailPath(p) {
    const sp = shortPath(p), parts = sp.split('/').filter(Boolean);
    return parts.length <= 3 ? sp : '…/' + parts.slice(-2).join('/');
  }
  const baseName = (p) => (p || '').split('/').filter(Boolean).pop() || p || '';

  const FROM_RE = /^\[from ([^\]]+)\]\s*/;
  function dispTitle(s) {
    const t = (s.title || '').replace(FROM_RE, '').trim();
    return t || (s.excerpt || '').trim() || '(无标题)';
  }
  function fromAgent(s) {
    const e = S.relayTo.get(keyOf(s));
    if (e) return e.src;
    const m = (s.title || '').match(FROM_RE);
    const a = m && m[1].toLowerCase();
    return a && NAME[a] ? a : null;
  }
  const norm = (t) => (t || '').toLowerCase().replace(/[\s\p{P}\p{S}]+/gu, '');
  function showExcerpt(s) {
    if (!s.excerpt) return false;
    const a = norm(dispTitle(s)).slice(0, 16), b = norm(s.excerpt).slice(0, 16);
    if (!b) return false;
    return !(a.startsWith(b) || b.startsWith(a));
  }

  function sod(t) { const d = new Date(t); d.setHours(0, 0, 0, 0); return d.getTime(); }
  const hm = (t) => { const d = new Date(t); return pad(d.getHours()) + ':' + pad(d.getMinutes()); };
  const hms = (t) => hm(t) + ':' + pad(new Date(t).getSeconds());
  function ymd(t) {
    const d = new Date(t);
    return (d.getFullYear() !== new Date().getFullYear() ? d.getFullYear() + '-' : '') + pad(d.getMonth() + 1) + '-' + pad(d.getDate());
  }
  function cardTime(t) {
    if (!t) return '';
    const t0 = sod(Date.now());
    if (t >= t0 - DAY) return hm(t);
    if (t >= t0 - 6 * DAY) return WEEK[new Date(t).getDay()] + ' ' + hm(t);
    return ymd(t);
  }
  function relTime(t) {
    if (!t) return '';
    const t0 = sod(Date.now());
    if (t >= t0) return '今天 ' + hm(t);
    if (t >= t0 - DAY) return '昨天 ' + hm(t);
    if (t >= t0 - 6 * DAY) return WEEK[new Date(t).getDay()] + ' ' + hm(t);
    return ymd(t) + ' ' + hm(t);
  }
  function groupOf(t) {
    if (!t) return ['x', '时间未知', ''];
    const t0 = sod(Date.now()), d = new Date(t), md_ = `${d.getMonth() + 1} 月 ${d.getDate()} 日`;
    if (t >= t0) return ['d0', '今天', md_];
    if (t >= t0 - DAY) return ['d1', '昨天', md_];
    if (t >= t0 - 6 * DAY) return ['d7', '近 7 天', ''];
    if (t >= t0 - 29 * DAY) return ['d30', '近 30 天', ''];
    const y = d.getFullYear() !== new Date().getFullYear() ? d.getFullYear() + ' 年 ' : '';
    return ['m' + d.getFullYear() + pad(d.getMonth()), y + (d.getMonth() + 1) + ' 月', ''];
  }
  function dur(ms) {
    if (ms == null) return '';
    if (ms < 1000) return ms + 'ms';
    if (ms < 60000) return (ms / 1000).toFixed(ms < 10000 ? 1 : 0) + 's';
    const m = Math.floor(ms / 60000), s = Math.round((ms % 60000) / 1000);
    return m + 'm' + (s ? ' ' + s + 's' : '');
  }
  function bytes(n) {
    if (n == null) return '';
    const u = ['B', 'KB', 'MB', 'GB'];
    let i = 0;
    while (n >= 1024 && i < 3) { n /= 1024; i++; }
    return (i ? n.toFixed(n < 10 ? 1 : 0) : n) + ' ' + u[i];
  }
  const chars = (n) => (n >= 1000 ? (n / 1000).toFixed(1) + 'k 字' : n + ' 字');
  const errText = (e) => String((e && e.message) || e || '未知错误');

  function prefs(save) {
    try {
      if (save) localStorage.setItem('baton.prefs', JSON.stringify({ layout: S.layout, sort: S.sort, older: S.older }));
      else Object.assign(S, JSON.parse(localStorage.getItem('baton.prefs') || '{}'));
    } catch (e) { /* storage unavailable for this origin: keep defaults */ }
  }

  // ---------------------------------------------------------------- plugins
  function setPlugins(res) {
    S.plugins = res.plugins;
    AGENTS = [];
    WRITABLE = [];
    for (const p of res.plugins) {
      PLUG[p.id] = p;
      NAME[p.id] = p.name;
      COLOR[p.id] = p.color;
      ALIAS[p.id] = (p.aliases || []).join(' ');
      ICON[p.id] = p.icon || '';
      if (!p.enabled) continue;
      AGENTS.push(p.id);
      if (p.writable) WRITABLE.push(p.id);
    }
    if (!WRITABLE.includes(S.target)) S.target = WRITABLE[0] || null;
  }

  // Returns true when the user has never chosen their agents (first run).
  async function loadPlugins() {
    try {
      const res = await B.engine(['plugins']);
      setPlugins(res);
      return !!res.first_run;
    } catch (e) {
      toast('读取 Agent 列表失败:' + errText(e).slice(0, 200), { err: true });
      return false;
    }
  }

  // ---------------------------------------------------------------- data
  function rebuild() {
    const all = [];
    for (const a of AGENTS) for (const s of S.byAgent[a] || []) all.push(s);
    all.sort((x, y) => (y.updated_ms || 0) - (x.updated_ms || 0));
    S.sessions = all;
    S.byKey = new Map(all.map((s) => [keyOf(s), s]));
    S.relayFrom = new Map();
    S.relayTo = new Map();
    for (const e of S.history) {
      const k = K(e.src, e.src_id);
      if (!S.relayFrom.has(k)) S.relayFrom.set(k, []);
      S.relayFrom.get(k).push(e);
      if (!S.relayTo.has(K(e.dst, e.dst_id))) S.relayTo.set(K(e.dst, e.dst_id), e);
    }
  }

  async function loadAgent(a) {
    S.status[a] = 'loading';
    try {
      S.byAgent[a] = await B.engine(['list', '--agent', a, '--limit', '5000']);
      S.status[a] = 'ok';
      delete S.errors[a];
    } catch (e) {
      S.status[a] = 'error';
      S.errors[a] = errText(e).slice(0, 500);
    }
    rebuild();
    soon();
  }

  async function loadHistory() {
    try { S.history = await B.engine(['history']); } catch (e) { /* keep the previous log */ }
    rebuild();
    soon();
  }

  let reloading = null;
  function reloadData(manual) {
    if (!reloading) {
      reloading = Promise.allSettled([...AGENTS.map(loadAgent), loadHistory()]).then(() => {
        reloading = null;
        if (manual) toast('已刷新 · ' + S.sessions.length + ' 个会话');
      });
    }
    return reloading;
  }

  let soonRaf = 0;
  function soon() {
    if (soonRaf) return;
    soonRaf = requestAnimationFrame(() => {
      soonRaf = 0;
      if (S.drag && S.drag.on) { S.pendingRender = true; return; } // keep the placeholder while dragging
      if (S.view === 'home') renderHome();
      else if (S.r) renderSide();
      if (S.pal) renderPalList();
    });
  }

  // Sessions not updated in the last RECENT_DAYS days are hidden on the home list until S.older is on.
  // This only changes what the list shows. Nothing is archived or written.
  const RECENT_DAYS = 14;
  const isRecent = (s) => (s.updated_ms || 0) >= Date.now() - RECENT_DAYS * DAY;
  const timeOK = (s) => S.older || isRecent(s);
  const olderCount = (list) => list.filter((s) => !isRecent(s)).length;
  const inScope = (s) => (!S.agent || s.source === S.agent) && (!S.dir || s.cwd === S.dir);
  const libSessionsAll = () => S.sessions.filter((s) => (S.lib === 'archived' ? s.archived : !s.archived));
  const libSessions = () => libSessionsAll().filter(timeOK);
  function counts() {
    let active = 0, archived = 0;
    for (const s of S.sessions) {
      if (!timeOK(s)) continue;
      s.archived ? archived++ : active++;
    }
    return { active, archived, relay: S.history.length };
  }
  function itemsForAgent(a) {
    if (S.lib === 'relay') return S.history.filter((e) => !a || e.src === a || e.dst === a);
    return libSessions().filter((s) => !a || s.source === a);
  }
  function visibleSessions() {
    let a = libSessions().filter(inScope);
    if (S.sort === 'turns') a = a.slice().sort((x, y) => (y.message_count || 0) - (x.message_count || 0));
    return a;
  }
  function relaySession(e) { return S.byKey.get(K(e.src, e.src_id)) || S.byKey.get(K(e.dst, e.dst_id)) || null; }
  function visibleRelay() {
    let a = S.history;
    if (S.agent) a = a.filter((e) => e.src === S.agent || e.dst === S.agent);
    if (S.dir) a = a.filter((e) => { const s = relaySession(e); return s && s.cwd === S.dir; });
    return a;
  }

  // ---------------------------------------------------------------- home: tiles & filters
  function sparkHTML(times) {
    const t0 = sod(Date.now()), c = new Array(14).fill(0);
    for (const t of times) {
      if (!t) continue;
      const d = Math.round((t0 - sod(t)) / DAY);
      if (d >= 0 && d < 14) c[13 - d]++;
    }
    const mx = Math.max(1, ...c);
    return '<div class="spark">' + c.map((v, i) =>
      `<i class="${i >= 12 && v ? 'h' : ''}" style="height:${v ? Math.max(5, Math.round((26 * v) / mx)) : 3}px"></i>`).join('') + '</div>';
  }

  function tileHTML(a) {
    const items = itemsForAgent(a);
    const times = items.map((x) => (S.lib === 'relay' ? x.ts : x.updated_ms));
    const pending = (x) => S.status[x] === 'loading' && !S.byAgent[x];
    const loading = a ? pending(a) : AGENTS.every(pending);
    const failed = a && S.status[a] === 'error' && !S.byAgent[a];
    const t0 = sod(Date.now());
    const today = times.filter((t) => t >= t0).length, week = times.filter((t) => t >= t0 - 6 * DAY).length;
    const unit = S.lib === 'relay' ? '次转交' : '个会话';
    const sub = failed ? '读取失败' : loading ? '读取中…' : !a ? unit : today ? `今天 ${today}` : week ? `本周 ${week}` : unit;
    const on = (S.agent || null) === (a || null);
    const head = a
      ? `${av(a)}${esc(NAME[a])}`
      : `<span class="all">${ic('stack')}</span>全部`;
    return `<button class="tile${on ? ' on' : ''}" data-act="agent" data-agent="${a || ''}"${failed ? ` title="${esc(S.errors[a])}"` : ''}>
<div class="top">${head}</div>
<div class="bot"><div class="num${loading || failed ? ' ld' : ''}">${loading || failed ? '—' : items.length}<small>${sub}</small></div>${loading || failed ? '' : sparkHTML(times)}</div></button>`;
  }

  function filtersHTML() {
    const c = counts();
    const chip = (lib, label, n) => `<button class="chip${S.lib === lib ? ' on' : ''}" data-act="lib" data-lib="${lib}">${label}<span class="n">${n}</span></button>`;
    const dir = S.dir
      ? `<button class="chip set" data-act="dirmenu" title="${esc(S.dir)}">${ic('folder', 's')}${esc(tailPath(S.dir))}<span class="x" data-act="dirclear">${ic('x', 's')}</span></button>`
      : `<button class="chip" data-act="dirmenu">${ic('folder', 's')}所有目录${ic('down', 's')}</button>`;
    const older = S.lib === 'relay' ? '' : `<button class="chip${S.older ? ' on' : ''}" data-act="older" title="超过 ${RECENT_DAYS} 天没有更新的会话只是隐藏,不会被删除或归档">显示 2 周前的会话<span class="n">${olderCount(libSessionsAll())}</span></button>`;
    return chip('active', '活跃', c.active) + chip('relay', '转交记录', c.relay) + chip('archived', '已归档', c.archived) + older +
      '<span class="vsep"></span>' + dir +
      `<div class="flt-r"><button class="chip" data-act="sortmenu">${ic('sort', 's')}${S.sort === 'turns' ? '轮数最多' : '最近更新'}</button>
<div class="seg"><button class="${S.layout === 'grid' ? 'on' : ''}" data-act="layout" data-v="grid" title="网格"><svg><use href="#i-gridv"/></svg></button><button class="${S.layout === 'list' ? 'on' : ''}" data-act="layout" data-v="list" title="列表"><svg><use href="#i-listv"/></svg></button></div></div>`;
  }

  // ---------------------------------------------------------------- home: content
  function badges(s) {
    const rel = S.relayFrom.get(keyOf(s)) || [], fa = fromAgent(s);
    let b = '';
    if (fa) b += `<span class="bd from">${ic('swap')}来自 ${esc(NAME[fa])}</span>`;
    if (rel.length) b += `<span class="bd rl">${ic('swap')}已转交 ${rel.length}</span>`;
    if (s.native_archived && !s.archived) b += `<span class="bd na" title="在 ${esc(NAME[s.source])} 里已归档,和本工具的归档无关">${ic('arch')}原端归档</span>`;
    return b;
  }

  function cardHTML(s) {
    const k = keyOf(s);
    return `<div class="card${S.focus === k ? ' focus' : ''}" data-act="pick" data-key="${esc(k)}">
<div class="h">${av(s.source)}<b>${esc(NAME[s.source])}</b><span class="t">${esc(cardTime(s.updated_ms))}</span></div>
<div class="ttl">${esc(dispTitle(s))}</div>${showExcerpt(s) ? `<div class="ex">${esc(s.excerpt)}</div>` : ''}
<div class="f">${s.message_count || 0} 轮<span class="p" title="${esc(s.cwd)}">${esc(tailPath(s.cwd))}</span><span class="r">${badges(s)}</span></div></div>`;
  }

  function rowHTML(s) {
    const k = keyOf(s);
    return `<div class="row${S.focus === k ? ' focus' : ''}" data-act="pick" data-key="${esc(k)}">${av(s.source)}<span class="ttl">${esc(dispTitle(s))}</span>
<span class="r">${badges(s)}</span><span class="p" title="${esc(s.cwd)}">${esc(tailPath(s.cwd))}</span><span class="n">${s.message_count || 0} 轮</span><span class="t">${esc(cardTime(s.updated_ms))}</span></div>`;
  }

  function relayCardHTML(e) {
    const src = S.byKey.get(K(e.src, e.src_id)), dst = S.byKey.get(K(e.dst, e.dst_id));
    const s = src || dst;
    return `<div class="card hcard" data-act="openrelay" data-id="${e.id}">
<div class="hroute">${av(e.src)}<b>${esc(NAME[e.src] || e.src)}</b><span class="ar">${ic('chev')}</span>${av(e.dst)}<b>${esc(NAME[e.dst] || e.dst)}</b><span class="t">${esc(cardTime(e.ts))}</span></div>
<div class="ttl">${esc(s ? dispTitle(s) : '(会话已不存在)')}</div>
<div class="f"><span class="bd ${e.mode === 'native' ? 'rl' : 'na'}">${e.mode === 'native' ? '原生写入' : '注入上下文'}</span>${e.note ? `<span class="bd na" title="${esc(e.note)}">原生失败,已降级</span>` : ''}
<span class="p">${esc(s ? tailPath(s.cwd) : '')}</span><span class="r">${dst ? '' : '<span class="gone">目标会话已删除</span>'}</span></div></div>`;
  }

  function block(label, sub, html) {
    return `<div class="day"><h3>${esc(label)}</h3><span>${esc(sub)}</span></div>${html}`;
  }

  function grouped(items, time, unit, render) {
    let h = '', cur = null, buf = [];
    const flush = () => {
      if (!cur) return;
      const sub = (cur[2] ? cur[2] + ' · ' : '') + buf.length + ' ' + unit;
      h += block(cur[1], sub, render(buf));
      buf = [];
    };
    for (const x of items) {
      const g = groupOf(time(x));
      if (!cur || cur[0] !== g[0]) { flush(); cur = g; }
      buf.push(x);
    }
    flush();
    return h;
  }

  function emptyHTML(icon, title, text, btn) {
    return `<div class="empty">${ic(icon)}<b>${esc(title)}</b><div>${esc(text)}</div>${btn || ''}</div>`;
  }

  function contentHTML() {
    if (!S.plugins) return block('读取中', '正在读取 Agent 列表', '');
    if (!AGENTS.length) return emptyHTML('tray', '还没有接入任何 Agent', '选择要读取的 Agent,它们的会话才会出现在这里。', '<button class="btn ink" data-act="setup">选择 Agent</button>');
    const anyLoaded = AGENTS.some((a) => S.byAgent[a]);
    if (!anyLoaded && AGENTS.some((a) => S.status[a] === 'loading')) {
      const sk = '<div class="card sk"><div class="skel" style="height:14px;width:40%"></div><div class="skel" style="height:18px;width:85%"></div><div class="skel" style="height:12px;width:70%"></div></div>';
      return block('读取中', '正在扫描本机的 Agent 会话', `<div class="grid">${sk.repeat(6)}</div>`);
    }
    const clear = (S.agent || S.dir) ? '<button class="btn" data-act="clearfilters">清除筛选</button>' : '';
    if (S.lib === 'relay') {
      const items = visibleRelay();
      if (!items.length) {
        return S.history.length ? emptyHTML('swap', '这个筛选下没有转交记录', '换一个 Agent 或目录试试。', clear)
          : emptyHTML('swap', '还没有转交记录', '把会话卡片拖到底部的 Agent 上,或在会话里按 ⌘↵,就能把它转交出去。');
      }
      return grouped(items, (e) => e.ts, '次转交', (buf) => `<div class="grid">${buf.map(relayCardHTML).join('')}</div>`);
    }
    const items = visibleSessions();
    if (!items.length) {
      if (S.agent && S.status[S.agent] === 'error') {
        return emptyHTML('warn', `读取 ${NAME[S.agent]} 失败`, S.errors[S.agent] || '', '<button class="btn" data-act="reload">重试</button>');
      }
      const hidden = S.older ? 0 : olderCount(libSessionsAll().filter(inScope));
      if (hidden) return emptyHTML('tray', '2 周内没有会话', `有 ${hidden} 个更早的会话被隐藏,它们没有被删除或归档。`, '<button class="btn" data-act="older">显示 2 周前的会话</button>');
      if (S.agent || S.dir) return emptyHTML('search', '这个筛选下没有会话', '换一个 Agent 或目录试试。', clear);
      if (S.lib === 'archived') return emptyHTML('arch', '还没有归档的会话', '在会话卡片上右键,或打开会话后按 ⌘E 归档。');
      return emptyHTML('tray', '没有找到本机的 Agent 会话', '确认已安装 OpenCode、DeepSeek Harness、WorkBuddy 或 Antigravity,并且有历史会话。', '<button class="btn" data-act="reload">重新扫描</button>');
    }
    const render = (buf) => (S.layout === 'list' ? `<div class="rows">${buf.map(rowHTML).join('')}</div>` : `<div class="grid">${buf.map(cardHTML).join('')}</div>`);
    if (S.sort === 'turns') return block('按轮数排序', items.length + ' 个会话', render(items));
    return grouped(items, (s) => s.updated_ms, '个会话', render);
  }

  function renderHome() {
    $('#tiles').innerHTML = [null, ...AGENTS].map(tileHTML).join('');
    $('#filters').innerHTML = filtersHTML();
    const sc = $('#scroll'), top = sc.scrollTop;
    sc.innerHTML = contentHTML();
    sc.scrollTop = top;
    regions();
  }

  function resetScroll() { $('#scroll').scrollTop = 0; }
  function ensureHome() { if (S.view !== 'home') goHome(); }
  function setAgent(a) { ensureHome(); S.agent = a || null; resetScroll(); renderHome(); }
  function setLib(l) { ensureHome(); S.lib = l; S.focus = null; resetScroll(); renderHome(); }
  function setDir(d) { ensureHome(); S.dir = d || null; resetScroll(); renderHome(); }
  function setLayout(v) { ensureHome(); S.layout = v; prefs(true); renderHome(); }
  function setSort(v) { ensureHome(); S.sort = v; prefs(true); resetScroll(); renderHome(); }
  function setOlder(v) { ensureHome(); S.older = v; prefs(true); resetScroll(); renderHome(); }

  // ---------------------------------------------------------------- reader
  function userText(m) { return m.blocks.filter((b) => b.kind === 'text').map((b) => b.text).join('\n').trim(); }
  function statsOf(d) {
    const st = { users: 0, messages: d.messages.length, tools: 0, toolErr: 0, reasoning: 0, files: 0 };
    for (const m of d.messages) {
      if (m.role === 'user') st.users++;
      for (const b of m.blocks) {
        if (b.kind === 'tool') { st.tools++; if (b.tool && b.tool.status === 'error') st.toolErr++; }
        else if (b.kind === 'reasoning') st.reasoning++;
        else if (b.kind === 'file') st.files++;
      }
    }
    return st;
  }
  function lastModel(d) {
    for (let i = d.messages.length - 1; i >= 0; i--) if (d.messages[i].role !== 'user' && d.messages[i].model) return d.messages[i].model;
    return '';
  }
  function timeRange(d) {
    const ts = d.messages.map((m) => m.time_ms).filter(Boolean);
    if (!ts.length) return '';
    const a = Math.min(...ts), b = Math.max(...ts);
    const fa = ymd(a) + ' ' + hm(a);
    return sod(a) === sod(b) ? fa + ' – ' + hm(b) : fa + ' – ' + ymd(b) + ' ' + hm(b);
  }
  function buildTurns(d) {
    const turns = [];
    let cur = null, n = 0;
    d.messages.forEach((m, i) => {
      if (m.role === 'user') { cur = { u: i, a: [], n: ++n }; turns.push(cur); }
      else { if (!cur) { cur = { u: -1, a: [], n: 0 }; turns.push(cur); } cur.a.push(i); }
    });
    return turns;
  }

  function ractsHTML(s) {
    return `<button class="btn" data-act="rarchive">${ic(s.archived ? 'unarch' : 'arch', 's')}${s.archived ? '取消归档' : '归档'}<span class="kb">⌘E</span></button>
<button class="btn" data-act="rcopycwd"${s.cwd ? '' : ' disabled'}>${ic('copy', 's')}复制路径</button>
<button class="btn" data-act="rmore" title="更多">${ic('more', 's')}</button>`;
  }

  function readerShellHTML(s) {
    return `<div class="rtb" id="rtb"><div class="lights"><i style="background:#FF5F57"></i><i style="background:#FEBC2E"></i><i style="background:#28C840"></i></div>
<button class="back" data-act="back">${ic('left', 's')}${S.r.from === 'relay' ? '转交记录' : '全部会话'}</button>
<span class="crumb">${av(s.source)}${esc(NAME[s.source])}${ic('chev', 's')}${esc(relTime(s.updated_ms))}</span>
<div class="acts" id="racts">${ractsHTML(s)}</div></div>
<div class="rbody"><nav class="rail" id="rail"></nav><main class="doc" id="doc"><div class="inner" id="docin"></div></main><aside class="side" id="side"></aside></div>`;
  }

  function docHeadHTML(s, d) {
    const st = d && statsOf(d), model = d ? lastModel(d) : '', range = d ? timeRange(d) : '';
    return `<span class="ap">${av(s.source)}${esc(NAME[s.source])}${model ? ' · ' + esc(model) : ''}</span>
<h1 class="sel">${esc(dispTitle(s))}</h1>
<div class="sub">${st ? `<span><b>${st.users}</b> 轮</span><span><b>${st.messages}</b> 条消息</span><span><b>${st.tools}</b> 次工具调用</span>` : ''}${s.cwd ? `<span class="mono sel">${esc(shortPath(s.cwd))}</span>` : ''}${range ? `<span>${esc(range)}</span>` : ''}</div>`;
  }

  function railHTML() {
    const { d, turns } = S.r;
    let h = `<h6>对话进程 · ${turns.filter((t) => t.u >= 0).length} 轮</h6><div class="tl">`;
    turns.forEach((t, k) => {
      const um = t.u >= 0 ? d.messages[t.u] : null;
      const tools = [];
      for (const i of t.a) for (const b of d.messages[i].blocks) if (b.kind === 'tool') tools.push(b.tool && b.tool.status);
      const sq = tools.slice(0, 24).map((st) => `<span class="${st === 'error' ? 'e' : ''}"></span>`).join('') + (tools.length > 24 ? `<em>+${tools.length - 24}</em>` : '');
      const label = um ? '#' + t.n + (um.time_ms ? ' · ' + hm(um.time_ms) : '') : '开场';
      h += `<button class="ti${k === S.r.active ? ' on' : ''}" data-act="turn" data-k="${k}"><i>${esc(label)}</i><span class="q1">${esc(um ? userText(um).slice(0, 90) || '(空消息)' : '助手先开口')}</span>${tools.length ? `<div class="tk">${sq}</div>` : ''}</button>`;
    });
    return h + '</div><div class="leg"><div><span></span>工具调用</div><div><span style="background:var(--coral)"></span>调用失败</div></div>';
  }

  function fileChip(b) {
    const ex = b.extra || {};
    return `<span class="att">${ic('file', 's')}${esc(ex.filename || ex.mime || '附件')}</span>`;
  }

  function toolsHTML(list) {
    const MAX = 6;
    let h = '<div class="tcl">';
    list.forEach(([i, j, b], n) => {
      const t = b.tool || {};
      const st = t.status === 'error' ? 'e' : t.status === 'pending' ? 'p' : '';
      h += `<div class="trw"${n >= MAX ? ' hidden' : ''}><button class="tr" data-act="tool" data-m="${i}" data-b="${j}" title="点击查看输出"><span class="dotk ${st}"></span><span class="nm">${esc(t.name || 'tool')}</span><span class="ar">${esc(t.args || '')}</span><span class="du">${esc(dur(t.duration_ms))}</span></button></div>`;
    });
    if (list.length > MAX) h += `<button class="tmore" data-act="tmore">展开其余 ${list.length - MAX} 个工具调用</button>`;
    return h + '</div>';
  }

  function turnHTML(t, k) {
    const d = S.r.d;
    let h = `<section class="turn" id="turn-${k}">`;
    if (t.u >= 0) {
      const m = d.messages[t.u], txt = userText(m);
      const long = txt.length > 700 || (txt.match(/\n/g) || []).length > 7;
      h += `<div class="q"><div class="m">#${t.n} · 你${m.time_ms ? ' · ' + esc(hm(m.time_ms)) : ''}</div><div class="qt sel${long ? ' clamp' : ''}">${esc(txt || '(空消息)')}</div>${long ? '<button class="more" data-act="qmore">展开全文</button>' : ''}${m.blocks.filter((b) => b.kind === 'file').map(fileChip).join('')}</div>`;
    }
    if (t.a.length) {
      const first = d.messages[t.a[0]];
      h += `<div class="ans"><div class="am">${esc(NAME[S.r.item.source])}${first.model ? ' · ' + esc(first.model) : ''}${first.time_ms ? ' · ' + esc(hm(first.time_ms)) : ''}</div>`;
      let tools = [];
      const flush = () => { if (tools.length) { h += toolsHTML(tools); tools = []; } };
      for (const i of t.a) {
        d.messages[i].blocks.forEach((b, j) => {
          if (b.kind === 'tool') { tools.push([i, j, b]); return; }
          flush();
          if (b.kind === 'text') { if (b.text.trim()) h += `<div class="md sel">${md(b.text)}</div>`; }
          else if (b.kind === 'reasoning') {
            if (b.text.trim()) h += `<button class="think" data-act="think">${ic('brain', 's')}推理过程 · ${chars(b.text.length)}${ic('chev', 's chev')}</button><div class="thinkbody sel" hidden>${esc(b.text)}</div>`;
          } else if (b.kind === 'file') h += fileChip(b);
        });
      }
      flush();
      h += '</div>';
    }
    return h + '</section>';
  }

  let sentinelObs = null;
  function renderMoreTurns(upto) {
    const r = S.r;
    if (!r || !r.d) return;
    const end = Math.min(r.turns.length, Math.max(upto || 0, r.rendered + CHUNK));
    let h = '';
    for (let k = r.rendered; k < end; k++) h += turnHTML(r.turns[k], k);
    const old = $('#sentinel');
    if (old) old.remove();
    $('#docin').insertAdjacentHTML('beforeend', h + (end < r.turns.length ? '<div class="loadmore" id="sentinel">继续加载…</div>' : ''));
    r.rendered = end;
    r.turnEls = $$('#docin .turn');
    const sent = $('#sentinel');
    if (sentinelObs) sentinelObs.disconnect();
    if (sent) {
      sentinelObs = new IntersectionObserver((es) => { if (es.some((x) => x.isIntersecting)) renderMoreTurns(); }, { root: $('#doc'), rootMargin: '800px' });
      sentinelObs.observe(sent);
    }
  }

  function onDocScroll() {
    const r = S.r;
    if (!r || r.raf) return;
    r.raf = requestAnimationFrame(() => {
      r.raf = 0;
      const doc = $('#doc');
      if (!doc || !r.turnEls) return;
      const top = doc.getBoundingClientRect().top;
      let k = 0;
      for (let i = 0; i < r.turnEls.length; i++) {
        if (r.turnEls[i].getBoundingClientRect().top - top <= 90) k = i; else break;
      }
      setActiveTurn(k);
    });
  }
  function setActiveTurn(k) {
    const r = S.r;
    if (!r || k === r.active) return;
    r.active = k;
    const rail = $('#rail');
    const old = rail.querySelector('.ti.on');
    if (old) old.classList.remove('on');
    const ti = rail.querySelector(`.ti[data-k="${k}"]`);
    if (ti) { ti.classList.add('on'); ti.scrollIntoView({ block: 'nearest' }); }
  }
  function scrollToTurn(k) {
    if (!S.r || !S.r.d) return;
    if (k >= S.r.rendered) renderMoreTurns(k + 1);
    const el = $('#turn-' + k);
    if (el) el.scrollIntoView({ block: 'start' });
    setActiveTurn(k);
  }

  function fidelityHTML(st, mode) {
    const nat = mode === 'native';
    const rows = nat
      ? [['y', '用户与助手消息', st.messages], ['y', '推理过程', st.reasoning], ['y', '工具调用与输出', st.tools], st.files ? ['nn', '图片与附件', '不支持'] : null]
      : [['hh', '合并成 1 条上下文消息', st.messages], ['nn', '推理过程', '不保留'], ['hh', '工具调用转成文本', st.tools], st.files ? ['nn', '图片与附件', '不支持'] : null];
    const green = nat ? (st.files ? 9 : 10) : 4, half = nat ? 0 : 3;
    const meter = Array.from({ length: 10 }, (_, i) => `<i class="${i < green ? '' : i < green + half ? 'h' : 'x'}"></i>`).join('');
    const icon = { y: 'check', hh: 'minus', nn: 'x' };
    return `<div class="fid"><h5>保真度<span>${nat ? '原生写入' : '注入上下文'} · 预计</span></h5><div class="meter">${meter}</div><div class="fl">${rows.filter(Boolean).map(([c, l, v]) =>
      `<div><span class="${c}"><svg><use href="#i-${icon[c]}"/></svg></span>${esc(l)}<span class="v">${esc(v)}</span></div>`).join('')}</div></div>`;
  }

  function cwdHTML(s) {
    const cur = S.cwd || s.cwd;
    if (S.cwdEdit) {
      return `<div class="cwd"><div class="lb">新会话的工作目录</div><input id="cwdin" class="cwdin mono" value="${esc(cur)}" placeholder="${esc(s.cwd || '/')}" spellcheck="false" autocomplete="off"></div>`;
    }
    return `<div class="cwd"><div class="lb">新会话的工作目录</div><div class="cv"><span class="mono" title="${esc(cur)}">${esc(shortPath(cur) || '(未知)')}</span><button data-act="cwdedit">更改</button></div></div>`;
  }

  function histHTML(s) {
    const k = keyOf(s);
    const all = [];
    const inn = S.relayTo.get(k);
    if (inn) all.push([inn, 'in']);
    for (const e of S.relayFrom.get(k) || []) all.push([e, 'out']);
    if (!all.length) return '<div class="hist"><h5>转交历史</h5><div class="none">还没有转交过</div></div>';
    return '<div class="hist"><h5>转交历史</h5>' + all.map(([e, dir]) => {
      const a = dir === 'in' ? e.src : e.dst;
      const exists = S.byKey.has(dir === 'in' ? K(e.src, e.src_id) : K(e.dst, e.dst_id));
      return `<button class="hr" data-act="hist" data-id="${e.id}" data-dir="${dir}">${av(a)}${dir === 'in' ? '来自 ' : '→ '}${esc(NAME[a] || a)} · ${e.mode === 'native' ? '原生' : '注入'}${exists ? '' : ' · <span class="gone">已删除</span>'}<span class="t">${esc(relTime(e.ts))}</span></button>`;
    }).join('') + '</div>';
  }

  function renderSide() {
    const side = $('#side');
    if (!S.r || !side) return;
    const s = S.r.item, d = S.r.d;
    if (!WRITABLE.includes(S.target) || S.target === s.source) S.target = WRITABLE.find((a) => a !== s.source);
    const busy = S.job && S.job.status === 'running';
    const mode = effMode(S.target, S.mode);
    const tg = AGENTS.filter((a) => a !== s.source).map((a) => {
      if (!WRITABLE.includes(a)) return `<div class="tg off">${av(a)}<div class="c"><b>${esc(NAME[a])}</b><small>只读来源,不能写入</small></div></div>`;
      const n = (S.byAgent[a] || []).length;
      return `<button class="tg${S.target === a ? ' on' : ''}" data-act="target" data-a="${a}">${av(a)}<div class="c"><b>${esc(NAME[a])}</b><small>${effMode(a, S.mode) === 'native' ? '可 resume' : '新会话 + 上下文'} · ${n} 个会话</small></div><span class="rb"></span></button>`;
    }).join('');
    const noNat = !nativeOK(S.target);
    side.innerHTML = `<div><h4>转交给</h4><div class="d">在目标里新建会话,原会话保持不变</div></div><div class="tgl">${tg}</div>
<div class="mswitch"><button class="${mode === 'native' ? 'on' : ''}" data-act="mode" data-m="native"${noNat ? ' disabled title="' + esc(NAME[S.target]) + ' 只支持注入上下文"' : ''}>原生写入</button><button class="${mode === 'inject' ? 'on' : ''}" data-act="mode" data-m="inject">注入上下文</button></div>
<div class="mhint">${mode === 'native' ? `转换成 ${esc(NAME[S.target])} 自己的会话格式,打开后可以直接续接。` : noNat ? `${esc(NAME[S.target])} 的会话格式未公开,只能新建一个会话,把原对话整理成一条上下文消息。` : '新建一个会话,把原对话整理成一条上下文消息。兼容性最好,但不保留工具调用结构。'}</div>
${quitReq(S.target) ? `<div class="mwarn">转交前请先退出 ${esc(NAME[S.target])},写入完成后再重新打开,新会话才会出现在列表里。</div>` : ''}
${d ? fidelityHTML(statsOf(d), mode) : ''}${cwdHTML(s)}
<button class="go" data-act="go"${!d || busy ? ' disabled' : ''}>${ic('swap')}${busy ? '有转交正在进行…' : '转交到 ' + esc(NAME[S.target])}${busy ? '' : '<span class="kb">⌘↵</span>'}</button>
${histHTML(s)}`;
    const inp = $('#cwdin');
    if (inp) {
      inp.focus();
      inp.select();
      const done = (keep) => { if (!S.cwdEdit) return; S.cwdEdit = false; if (keep) S.cwd = inp.value.trim(); renderSide(); };
      inp.addEventListener('keydown', (e) => {
        if (e.isComposing || e.keyCode === 229) return;
        if (e.key === 'Enter') { e.preventDefault(); done(true); }
        else if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); done(false); }
      });
      inp.addEventListener('blur', () => done(true));
    }
  }

  async function openReader(s, opts = {}) {
    if (!s) return;
    closeMenu();
    if (S.pal) closePalette();
    const prevTarget = S.target;
    S.view = 'reader';
    S.focus = keyOf(s);
    S.r = { item: s, d: null, turns: [], rendered: 0, active: 0, from: opts.from || (S.lib === 'relay' ? 'relay' : 'home'), token: {} };
    S.cwd = '';
    S.cwdEdit = false;
    S.mode = 'native';
    S.target = prevTarget;
    $('#home').hidden = true;
    const rd = $('#reader');
    rd.hidden = false;
    rd.innerHTML = readerShellHTML(s);
    $('#docin').innerHTML = docHeadHTML(s, null) + '<div class="loadmore">读取会话…</div>';
    renderSide();
    $('#doc').addEventListener('scroll', onDocScroll, { passive: true });
    setHash(s);
    regions();
    const token = S.r.token;
    try {
      const d = await B.engine(['show', s.source, s.session_id]);
      if (!S.r || S.r.token !== token) return;
      S.r.d = d;
      S.r.turns = buildTurns(d);
      $('#docin').innerHTML = docHeadHTML(s, d);
      if (!d.messages.length) $('#docin').insertAdjacentHTML('beforeend', emptyHTML('doc', '这个会话没有可显示的消息', '它可能只包含系统事件,或者还没有任何对话。'));
      $('#rail').innerHTML = railHTML();
      renderMoreTurns();
      renderSide();
    } catch (e) {
      if (!S.r || S.r.token !== token) return;
      $('#docin').innerHTML = docHeadHTML(s, null) + emptyHTML('warn', '读取会话失败', errText(e).slice(0, 400), '<button class="btn" data-act="retryshow">重试</button>');
    }
    ready('reader');
  }

  function goHome() {
    if (S.view === 'home') return;
    S.view = 'home';
    S.r = null;
    if (sentinelObs) { sentinelObs.disconnect(); sentinelObs = null; }
    const rd = $('#reader');
    rd.hidden = true;
    rd.innerHTML = '';
    $('#home').hidden = false;
    setHash(null);
    renderHome();
    const f = S.focus && $(`[data-key="${CSS.escape(S.focus)}"]`);
    if (f) f.scrollIntoView({ block: 'nearest' });
  }

  function setHash(s) {
    try { history.replaceState(null, '', s ? '#/s/' + encodeURIComponent(s.source) + '/' + encodeURIComponent(s.session_id) : '#'); }
    catch (e) { /* not fatal */ }
  }
  function hashKey() {
    const m = location.hash.match(/^#\/s\/([^/]+)\/(.+)$/);
    return m ? K(decodeURIComponent(m[1]), decodeURIComponent(m[2])) : null;
  }

  // ---------------------------------------------------------------- archive / copy / reveal
  async function toggleArchive(s) {
    if (!s) return;
    const to = !s.archived;
    s.archived = to;
    afterArchive();
    toast(`${to ? '已归档' : '已取消归档'}「${dispTitle(s).slice(0, 30)}」`, { action: { label: '撤销', run: () => toggleArchive(s) } });
    try { await B.engine(['archive', s.source, s.session_id, to ? '1' : '0']); }
    catch (e) { s.archived = !to; afterArchive(); toast('归档失败:' + errText(e), { err: true }); }
  }
  function afterArchive() {
    if (S.view === 'reader' && S.r) $('#racts').innerHTML = ractsHTML(S.r.item);
    else renderHome();
  }
  async function copy(text, msg) {
    try { await B.copy(text); toast(msg || '已复制'); } catch (e) { toast('复制失败:' + errText(e), { err: true }); }
  }
  async function reveal(path) {
    try { await B.reveal(path); } catch (e) { toast('无法在 Finder 中显示:' + errText(e), { err: true }); }
  }

  // ---------------------------------------------------------------- handoff job
  function logLine(job, cls, text) { job.log.push({ t: Date.now(), cls, text }); }

  function onJobEvent(job, ev) {
    if (!ev || !ev.step) return;
    if (ev.step === 'write' && ev.status === 'error' && ev.mode === 'native') job.fellBack = ev.message || true;
    job.steps[ev.step] = ev;
    const ms = ev.ms != null ? ` (${dur(ev.ms)})` : '';
    const src = NAME[job.item.source], dst = NAME[job.dst];
    const L = {
      read: { running: ['c', `› 读取 ${src} 会话 ${job.item.session_id}`], done: ['g', `✓ 读取完成 · ${ev.users} 轮 · ${ev.messages} 条消息 · ${ev.tools} 次工具调用${ms}`] },
      backup: { running: ['c', `› 在线备份 ${dst} 数据库`], done: ['g', `✓ 备份完成 · ${bytes(ev.bytes)} → ${baseName(ev.path)}${ms}`], skipped: ['d', `· 跳过备份:${ev.reason || ''}`] },
      write: { running: ['c', `› 写入 ${dst} · ${ev.mode === 'native' ? '原生会话' : '注入上下文'}`], done: ['g', `✓ 写入完成 · 新会话 ${ev.id}${ms}`] },
      verify: { running: ['c', `› 用 ${dst} 的读取器读回校验`], done: ['g', `✓ 校验一致 · ${ev.dst ? ev.dst.users : '?'} 轮 · ${ev.dst ? ev.dst.tools : '?'} 次工具调用${ms}`] },
    };
    const hit = L[ev.step] && L[ev.step][ev.status];
    if (hit) logLine(job, hit[0], hit[1]);
    else if (ev.status === 'error') logLine(job, ev.step === 'write' && ev.mode === 'native' ? 'y' : 'r', `! ${STEP_NAME[ev.step]}失败:${ev.message || ''}`);
    else if (ev.status === 'warn') logLine(job, 'y', ev.message ? `! 校验未完成:${ev.message}` : `! 校验有差异:轮数 ${ev.src.users} → ${ev.dst.users} · 工具调用 ${ev.src.tools} → ${ev.dst.tools}`);
    if (!job.bg) renderOverlay();
  }

  async function startHandoff(item, dst, rawMode, cwd) {
    if (!item || !WRITABLE.includes(dst) || dst === item.source) return;
    const mode = effMode(dst, rawMode);
    if (S.job && S.job.status === 'running') { toast('有一个转交正在进行,完成后再试'); return; }
    closePalette();
    closeMenu();
    const job = (S.job = { item, dst, mode, title: dispTitle(item), steps: {}, log: [], status: 'running', result: null, error: null, bg: false, fellBack: null });
    logLine(job, 'd', `开始转交 · ${NAME[item.source]} → ${NAME[dst]} · ${mode === 'native' ? '原生写入' : '注入上下文'}`);
    if (quitReq(dst)) logLine(job, 'y', `提示:${NAME[dst]} 必须先退出,否则写入会被拒绝`);
    renderOverlay();
    if (S.view === 'reader') renderSide();
    const args = ['handoff', item.source, item.session_id, dst, '--mode', mode, '--events'];
    if (cwd && cwd !== item.cwd) args.push('--cwd', cwd);
    try {
      const res = await B.handoff(args, (ev) => onJobEvent(job, ev));
      job.result = res;
      if (res && res.ok) { job.status = 'done'; logLine(job, 'g', '✓ 转交完成'); }
      else { job.status = 'error'; job.error = (res && res.error) || '未知错误'; logLine(job, 'r', '✗ ' + job.error); }
    } catch (e) {
      job.status = 'error';
      job.error = errText(e);
      logLine(job, 'r', '✗ ' + job.error);
    }
    if (S.job === job && !job.bg) renderOverlay();
    await reloadData();
    if (S.job !== job) return;
    if (job.bg) {
      toast(job.status === 'done' ? `已转交到 ${NAME[dst]}` : `转交到 ${NAME[dst]} 失败`, {
        err: job.status !== 'done', ms: 8000,
        action: { label: '查看', run: () => { job.bg = false; renderOverlay(); } },
      });
    } else renderOverlay();
    if (S.view === 'reader') renderSide();
  }

  function jobPct(j) {
    if (j.status === 'done') return 100;
    let p = 0;
    for (const k of STEPS) {
      const st = (j.steps[k] || {}).status;
      if (st === 'done' || st === 'skipped' || st === 'warn') p += STEP_W[k];
      else if (st === 'running') { p += STEP_W[k] / 2; break; }
      else if (k === 'write' && st === 'error') p += STEP_W[k] / 3;
      else break;
    }
    return Math.min(99, Math.round(p));
  }

  function stepDetail(k, e, j) {
    const st = e.status;
    if (k === 'read') return st === 'done' ? `${e.messages} 条消息` : st === 'running' ? '读取中' : '统一格式';
    if (k === 'backup') return st === 'done' ? bytes(e.bytes) : st === 'skipped' ? '无需备份' : st === 'running' ? '备份中' : st === 'error' ? '失败' : noBackup(j.dst) ? '无需备份' : '数据库';
    if (k === 'write') return st === 'done' ? (e.mode === 'native' ? '原生' : '注入') : st === 'running' ? (e.mode === 'native' ? '原生写入中' : '注入中') : st === 'error' ? '失败' : j.mode === 'native' ? '原生' : '注入';
    return st === 'done' ? '一致' : st === 'warn' ? '有差异' : st === 'running' ? '读回中' : '读回';
  }

  function relayHTML(j) {
    const pct = jobPct(j), st = j.status, res = j.result || {};
    const title = st === 'running' ? '正在转交' : st === 'done' ? '转交完成' : '转交失败';
    const modeLabel = (m) => (m === 'native' ? '原生写入' : '注入上下文');
    const pctHTML = st === 'done' ? '<div class="pct ok">100%</div>' : st === 'error' ? `<div class="pct err">${ic('warn', 'l')}</div>` : `<div class="pct">${pct}%</div>`;
    const steps = STEPS.map((k) => {
      const e = j.steps[k] || {}, cls = e.status || '';
      const o = cls === 'done' ? ic('check') : cls === 'error' ? ic('x') : cls === 'warn' ? ic('warn') : cls === 'running' ? '<i></i>' : cls === 'skipped' ? ic('minus') : ic(STEP_ICON[k]);
      return `<div class="stp ${cls}"><span class="o">${o}</span><b>${STEP_NAME[k]}</b><small>${esc(stepDetail(k, e, j))}</small></div>`;
    }).join('');
    const fill = (76 * (st === 'done' ? 100 : pct)) / 100;
    const log = `<div class="log">${j.log.map((l) => `<div><span class="d">${hms(l.t)}</span> <span class="${l.cls}">${esc(l.text)}</span></div>`).join('')}</div>`;
    let body = '';
    if (st === 'running') body = log;
    else if (st === 'error') body = `<div class="errbox"><b>没有完成转交。</b>${esc(j.error)}<br>原会话没有被修改${j.steps.backup && j.steps.backup.path ? ',目标数据库的备份已保留' : ''}。</div><div style="height:12px"></div>` + log;
    else {
      const id = res.id || '', dst = j.dst;
      const pm = PLUG[dst] || {};
      const cont = pm.resume_command
        ? `<span class="v"><span class="mono term">${esc(resumeCmd(dst, id))}</span><button class="lnk" data-act="copycmd">${ic('copy', 's')}复制命令</button></span>`
        : pm.open_hint
          ? `<span class="v">${esc(pm.open_hint.replace('{src}', j.item.source))}</span>`
          : `<span class="v">在 ${esc(NAME[dst])} 的会话列表里打开「[from ${esc(j.item.source)}] …」</span>`;
      const backup = res.backup
        ? `<span class="v"><span class="mono i3" title="${esc(res.backup)}">${esc(baseName(res.backup))}</span><button class="lnk" data-act="revealbackup">在 Finder 中显示</button></span>`
        : `<span class="v i3">${esc(noBackup(j.dst) && (PLUG[j.dst] || {}).no_backup_reason ? '无需备份 · ' + PLUG[j.dst].no_backup_reason : '无需备份')}</span>`;
      const v = res.verify || {};
      const verify = v.ok ? `<span class="v">读回一致 · ${v.dst.users} 轮 · ${v.dst.messages} 条消息 · ${v.dst.tools} 次工具调用</span>`
        : `<span class="v" style="color:var(--warn)">${v.error ? '读回失败:' + esc(v.error) : v.src ? `有差异:轮数 ${v.src.users} → ${v.dst.users} · 工具调用 ${v.src.tools} → ${v.dst.tools}` : '未校验'}</span>`;
      const warn = res.mode !== j.mode ? `<div class="warnbox">原生写入失败,已自动改用注入上下文:${esc(res.note || j.fellBack || '')}</div>` : '';
      body = `<div class="dn"><span class="k2">新会话 ID</span><span class="v"><span class="mono">${esc(id)}</span><button class="lnk" data-act="copyid">${ic('copy', 's')}复制</button></span>
<span class="k2">继续对话</span>${cont}<span class="k2">读回校验</span>${verify}<span class="k2">备份</span>${backup}</div>${warn}`;
    }
    const safe = noBackup(j.dst) ? '原会话只读,不会被修改 · 只新建会话目录' : '原会话只读,不会被修改 · 写入前先备份目标数据库';
    const newS = st === 'done' && res.id ? S.byKey.get(K(j.dst, res.id)) : null;
    const foot = st === 'running'
      ? `<span class="safe">${ic('shield')}${safe}</span><span class="sp"></span><button class="btn ink" data-act="jobbg">在后台继续</button>`
      : st === 'done'
        ? `<span class="safe">${ic('shield')}已记录到「转交记录」</span><span class="sp"></span><button class="btn" data-act="jobclose">完成</button>${newS ? '<button class="btn ink" data-act="jobopen">打开新会话<span class="kb">↵</span></button>' : ''}`
        : `<span class="safe">${ic('shield')}原会话未改动</span><span class="sp"></span><button class="btn" data-act="jobclose">关闭</button>${j.mode === 'native' ? '<button class="btn coral" data-act="jobinject">改用注入上下文重试</button>' : '<button class="btn coral" data-act="jobretry">重试</button>'}`;
    return `<div class="ov"><div class="relay">
<div class="rh"><div><h2>${title}</h2><p>${esc(NAME[j.item.source])}「${esc(j.title)}」→ ${esc(NAME[j.dst])} · ${modeLabel(st === 'done' ? res.mode || j.mode : j.mode)}</p></div>${pctHTML}</div>
<div class="route"><div class="end">${av(j.item.source)}${esc(NAME[j.item.source])}<small>来源</small></div>
<div class="pipe"><div class="bar"></div><div class="fill" style="left:12%;width:${fill}%"></div>${steps}</div>
<div class="end">${av(j.dst)}${esc(NAME[j.dst])}<small>目标</small></div></div>
${body}<div class="rf">${foot}</div></div></div>`;
  }

  // ---------------------------------------------------------------- overlays
  function renderOverlay() {
    const o = $('#overlay');
    if (S.pal) return;
    if (S.setup) { if (!syncSetup()) o.innerHTML = setupHTML(); regions(); return; }
    const j = S.job;
    if (j && !j.bg) {
      o.innerHTML = relayHTML(j);
      const lg = $('.log', o);
      if (lg) lg.scrollTop = lg.scrollHeight;
    } else o.innerHTML = '';
    regions();
  }

  function closeJob() {
    if (!S.job || S.job.status === 'running') return;
    S.job = null;
    renderOverlay();
    if (S.view === 'reader') renderSide();
  }

  // ---------------------------------------------------------------- agent chooser
  // Lists every discovered plugin. Checked plugins are read; a plugin that is not installed cannot be checked.
  // The settings / chooser overlay is rendered once per opening. Later changes (ticking an agent, switching tab,
  // saving, About data arriving) patch the DOM in place, so the open animation does not replay and icons are not rebuilt.
  const aboutKey = (st) => (st.about ? 'ok' : st.aboutErr ? 'err' : 'wait');

  function pageBodyHTML(st) {
    const rows = S.plugins || [];
    if (st.tab === 'about') return aboutHTML(st.about, st.aboutErr);
    const list = rows.map((p) => {
      const on = st.picked.has(p.id), locked = !p.available && !p.enabled;
      return `<button class="sw${on ? ' on' : ''}${locked ? ' off' : ''}" role="switch" aria-checked="${on}" data-act="setupck" data-id="${esc(p.id)}"${locked ? ' disabled' : ''}>${av(p.id)}<div class="c"><b>${esc(p.name)}</b><small>${p.available ? '已检测到' : '未检测到,不能启用'}</small></div><span class="sk"></span></button>`;
    }).join('');
    return `<h3>接入的 Agent</h3><p class="sub">勾选的 Agent 会被读取,也可以作为转交的来源和目标。取消勾选只是不再读取,不会删除它的任何数据,转交记录和归档标记也会保留。</p><div class="grp">${list}</div>`;
  }

  function pageFootHTML(st) {
    if (st.tab === 'about') return '<span class="sp"></span><button class="btn" data-act="setupclose">关闭</button>';
    const was = new Set((S.plugins || []).filter((p) => p.enabled).map((p) => p.id));
    const changed = st.picked.size !== was.size || [...st.picked].some((id) => !was.has(id));
    const hint = st.err ? `<span class="safe" style="color:var(--warn)">${esc(st.err)}</span>`
      : !st.picked.size ? '<span class="safe">至少选一个 Agent 才能保存</span>'
        : changed ? '<span class="safe">保存后会重新扫描会话</span>' : '<span class="safe">没有改动</span>';
    return `${hint}<span class="sp"></span><button class="btn" data-act="setupclose">取消</button><button class="btn ink" data-act="setupsave"${!st.picked.size || !changed || st.saving ? ' disabled' : ''}>${st.saving ? '保存中…' : '保存并重新扫描'}</button>`;
  }

  function pageHTML() {
    const st = S.setup;
    const nav = (t, icon, label) => `<button class="${st.tab === t ? 'on' : ''}" data-act="setuptab" data-tab="${t}">${ic(icon, 's')}${label}</button>`;
    return `<div class="ov"><div class="relay page">
<div class="pg-nav"><h2>设置</h2>${nav('agents', 'stack', '接入的 Agent')}${nav('about', 'info', '关于 Baton')}</div>
<div class="pg-main"><div class="pg-body" data-tab="${st.tab}" data-about="${aboutKey(st)}">${pageBodyHTML(st)}</div><div class="rf">${pageFootHTML(st)}</div></div>
</div></div>`;
  }

  function syncSwitches(scope, st) {
    $$('.sw', scope).forEach((b) => {
      const on = st.picked.has(b.dataset.id);
      b.classList.toggle('on', on);
      b.setAttribute('aria-checked', on);
    });
  }

  /** Update the already-open overlay in place. Returns false when it is not mounted, so the caller renders it. */
  function syncSetup() {
    const st = S.setup, root = $(st.first ? '.relay.setup' : '.relay.page', $('#overlay'));
    if (!root) return false;
    const foot = $('.rf', root);
    if (st.first) {
      syncSwitches(root, st);
      foot.innerHTML = setupFootHTML(st);
      return true;
    }
    $$('.pg-nav button', root).forEach((b) => b.classList.toggle('on', b.dataset.tab === st.tab));
    const body = $('.pg-body', root);
    if (body.dataset.tab !== st.tab || body.dataset.about !== aboutKey(st)) {
      body.innerHTML = pageBodyHTML(st);
      body.dataset.tab = st.tab;
      body.dataset.about = aboutKey(st);
    } else if (st.tab === 'agents') {
      syncSwitches(body, st);
    }
    foot.innerHTML = pageFootHTML(st);
    return true;
  }

  function aboutHTML(a, err) {
    const head = (v) => `<div class="about-head"><img src="img/app.png" alt="" draggable="false"><div><b>Baton</b><span>${v ? '版本 ' + esc(v) + ' · ' : ''}在多个 AI 编程 Agent 之间转交会话</span></div></div>`;
    if (err) return head('') + `<p class="sub" style="color:var(--warn);text-align:center">读取信息失败:${esc(err)}</p>`;
    if (!a) return head('') + '<p class="sub" style="text-align:center">读取中…</p>';
    const row = (k, v) => `<div class="kr"><span class="k">${k}</span><div class="v">${v}</div></div>`;
    const chips = a.plugins.map((p) => `<span class="chip${p.enabled ? '' : ' off'}">${av(p.id)}${esc(p.name)}</span>`).join('');
    const nOn = a.plugins.filter((p) => p.enabled).length;
    const big = a.backup_bytes > 1e9;
    const bad = Object.keys(a.plugin_errors || {});
    return head(a.version) + `<div class="grp">
${row('已接入', `<span class="chips" title="${nOn} / ${a.plugins.length} 个 Agent 已启用">${chips}</span>`)}
${row('转交记录', `${a.handoffs} 次`)}
${row('数据目录', `<span class="mono">${esc(shortPath(a.data_dir))}</span><button class="lnk" data-act="revealpath" data-path="${esc(a.data_dir)}">在 Finder 中显示</button>`)}
${row('备份', `${a.backup_files} 个文件 · ${esc(bytes(a.backup_bytes))}<button class="lnk" data-act="revealpath" data-path="${esc(a.backup_dir)}">在 Finder 中显示</button>${big ? '<span class="note">占用较大。每个 Agent 的数据库只保留最近 2 份备份,可按需手动清理</span>' : ''}`)}
${row('引擎', `Python ${esc(a.python)}`)}
${row('引擎位置', `<span class="mono">${esc(shortPath(a.engine_root))}</span>`)}
${row('项目主页', `<span class="mono">${esc(a.repo)}</span><button class="lnk" data-act="copyrepo" data-url="${esc(a.repo)}">${ic('copy', 's')}复制链接</button>`)}
</div>${bad.length ? `<p class="sub" style="margin:14px 0 0;color:var(--warn)">有 ${bad.length} 个 Agent 插件加载失败:${esc(bad.join('、'))}</p>` : ''}`;
  }

  async function loadAbout() {
    const st = S.setup;
    if (!st || st.about || st.aboutLoading) return;
    st.aboutLoading = true; st.aboutErr = '';
    try { st.about = await B.engine(['about']); } catch (e) { st.aboutErr = String(errText(e)).slice(0, 200); }
    if (S.setup === st) { st.aboutLoading = false; renderOverlay(); }
  }

  function setupFootHTML(st) {
    const hint = st.err ? `<span class="safe" style="color:var(--warn)">${esc(st.err)}</span>`
      : !st.picked.size ? '<span class="safe">至少选一个 Agent 才能保存</span>'
        : `<span class="safe">${ic('shield')}只改变接入设置,不修改任何 Agent 的数据</span>`;
    return `${hint}<span class="sp"></span><button class="btn" data-act="setupclose">稍后再说</button><button class="btn ink" data-act="setupsave"${!st.picked.size || st.saving ? ' disabled' : ''}>${st.saving ? '保存中…' : '保存'}</button>`;
  }

  function setupHTML() {
    if (!S.setup.first) return pageHTML();
    const st = S.setup, rows = S.plugins || [];
    const list = rows.map((p) => {
      const on = st.picked.has(p.id), locked = !p.available && !p.enabled;
      return `<button class="sw${on ? ' on' : ''}${locked ? ' off' : ''}" role="switch" aria-checked="${on}" data-act="setupck" data-id="${esc(p.id)}"${locked ? ' disabled' : ''}>${av(p.id)}<div class="c"><b>${esc(p.name)}</b><small>${p.available ? '已检测到' : '未检测到,不能启用'}</small></div><span class="sk"></span></button>`;
    }).join('');
    return `<div class="ov"><div class="relay setup">
<div class="rh"><div><h2>选择要接入的 Agent</h2><p>勾选后,这些 Agent 的会话才会被读取。未检测到的 Agent 不能勾选。</p></div></div>
<div class="setup-list"><div class="grp">${list}</div></div>
<div class="rf">${setupFootHTML(st)}</div>
</div></div>`;
  }

  function openSetup(first, tab) {
    const picked = new Set((S.plugins || []).filter((p) => p.enabled).map((p) => p.id));
    S.setup = { first: !!first, tab: tab || 'agents', picked, saving: false, err: '', about: null };
    closeMenu();
    $('#overlay').innerHTML = ''; // a new opening is rendered (and animated) fresh; later changes patch in place
    renderOverlay();
    if (S.setup.tab === 'about') loadAbout();
  }

  function closeSetup() {
    const st = S.setup;
    if (!st || st.saving) return;
    S.setup = null;
    renderOverlay();
    // Dismissed before any choice: this session reads the installed agents, and the chooser opens again next launch.
    if (st.first) reloadData();
  }

  async function saveSetup() {
    const st = S.setup;
    if (!st || st.saving || !st.picked.size) return;
    st.saving = true; st.err = '';
    renderOverlay();
    try {
      // Write every plugin, not only the changed ones: a complete set of rows is what ends the first run.
      for (const p of S.plugins) {
        const r = await B.engine(['plugins', 'set', p.id, st.picked.has(p.id) ? '1' : '0']);
        if (!r || r.ok !== true) throw new Error((r && r.error) || '未知错误');
      }
      await loadPlugins();
    } catch (e) {
      st.saving = false;
      st.err = '保存失败:' + String(e && e.message || e).slice(0, 200);
      renderOverlay();
      return;
    }
    S.setup = null;
    renderOverlay();
    reloadData();
  }

  // ---------------------------------------------------------------- command palette
  function markup(label, toks) {
    if (!toks.length) return esc(label);
    const low = label.toLowerCase(), hit = new Array(label.length).fill(false);
    for (const t of toks) {
      let i = low.indexOf(t);
      while (t && i >= 0) { for (let k = i; k < i + t.length; k++) hit[k] = true; i = low.indexOf(t, i + t.length); }
    }
    let h = '', on = false;
    for (let i = 0; i < label.length; i++) {
      if (hit[i] !== on) { h += hit[i] ? '<mark>' : '</mark>'; on = hit[i]; }
      h += esc(label[i]);
    }
    return h + (on ? '</mark>' : '');
  }

  function palItems() {
    const q = S.pal.q.trim().toLowerCase(), toks = q ? q.split(/\s+/) : [];
    const ctx = S.pal.ctx, out = [];
    const ok = (hay) => !toks.length || toks.every((t) => hay.includes(t));
    const add = (group, it) => {
      if (!ok((it.label + ' ' + (it.kw || '') + ' ' + (it.sub || '')).toLowerCase())) return;
      it.group = group;
      out.push(it);
    };
    if (ctx) {
      for (const a of WRITABLE) {
        if (a === ctx.source) continue;
        add('操作', { label: `转交到 ${NAME[a]}`, sub: !nativeOK(a) ? '注入上下文' + (quitReq(a) ? ' · 需先退出 ' + NAME[a] : '') : '原生写入 · 可 resume', kw: `转交 handoff ${ALIAS[a]} 原生 native`, icon: ic('swap'), kbd: ['↵'], run: (alt) => startHandoff(ctx, a, alt ? 'inject' : 'native', '') });
        if (toks.length) add('操作', { label: `转交到 ${NAME[a]}`, sub: '注入上下文', kw: `转交 handoff ${ALIAS[a]} 注入 inject 上下文`, icon: ic('swap'), kbd: ['⌥', '↵'], run: () => startHandoff(ctx, a, 'inject', '') });
      }
      add('操作', { label: ctx.archived ? '取消归档这个会话' : '归档这个会话', kw: 'archive 归档', icon: ic(ctx.archived ? 'unarch' : 'arch'), kbd: ['⌘', 'E'], run: () => toggleArchive(ctx) });
      add('操作', { label: '复制会话 ID', kw: 'copy id 复制', icon: ic('copy'), run: () => copy(ctx.session_id, '已复制会话 ID') });
      if (ctx.cwd) add('操作', { label: '在 Finder 中显示工作目录', kw: 'finder reveal 目录 folder', icon: ic('folder'), run: () => reveal(ctx.cwd) });
    }
    if (toks.length) {
      add('视图', { label: '显示全部 Agent', kw: 'all 全部 agent', icon: ic('stack'), kbd: ['⌘', '1'], run: () => setAgent(null) });
      AGENTS.forEach((a, i) => add('视图', { label: `只看 ${NAME[a]} 的会话`, sub: `${(S.byAgent[a] || []).length} 个`, kw: `${ALIAS[a]} 筛选 filter`, icon: av(a), img: true, kbd: ['⌘', String(i + 2)], run: () => setAgent(a) }));
      add('视图', { label: '活跃会话', kw: 'active 活跃', icon: ic('tray'), run: () => setLib('active') });
      add('视图', { label: '转交记录', kw: 'history relay 记录 转交', icon: ic('swap'), run: () => setLib('relay') });
      add('视图', { label: '已归档的会话', kw: 'archived 归档', icon: ic('arch'), run: () => setLib('archived') });
      add('视图', { label: S.layout === 'grid' ? '切换为列表视图' : '切换为网格视图', kw: 'layout list grid 视图 列表 网格', icon: ic(S.layout === 'grid' ? 'listv' : 'gridv'), run: () => setLayout(S.layout === 'grid' ? 'list' : 'grid') });
      add('视图', { label: '重新扫描所有 Agent', kw: 'refresh reload 刷新 扫描', icon: ic('refresh'), kbd: ['⌘', 'R'], run: () => reloadData(true) });
      add('视图', { label: '设置', sub: '选择接入的 Agent', kw: 'settings agent plugin 插件 接入 管理 启用 禁用 setup 设置', icon: ic('gear'), kbd: ['⌘', ','], run: () => openSetup(false, 'agents') });
      add('视图', { label: '关于 Baton', sub: '版本、数据目录、备份', kw: 'about version 版本 关于 信息 备份', icon: ic('info'), run: () => openSetup(false, 'about') });
      const hits = [];
      for (const s of S.sessions) {
        if (hits.length >= 8) break;
        if (ok((dispTitle(s) + ' ' + (s.excerpt || '') + ' ' + s.cwd + ' ' + ALIAS[s.source] + ' ' + s.session_id).toLowerCase())) hits.push(s);
      }
      hits.forEach((s) => out.push({ group: '会话', label: dispTitle(s), sub: `${NAME[s.source]} · ${relTime(s.updated_ms)}`, icon: av(s.source), img: true, run: () => openReader(s) }));
    } else {
      S.sessions.filter((s) => !s.archived && (!ctx || keyOf(s) !== keyOf(ctx))).slice(0, 5).forEach((s) =>
        out.push({ group: '最近会话', label: dispTitle(s), sub: `${NAME[s.source]} · ${relTime(s.updated_ms)}`, icon: av(s.source), img: true, run: () => openReader(s) }));
    }
    let n = 0;
    for (const e of S.history) {
      if (n >= 3) break;
      const s = relaySession(e);
      const label = s ? dispTitle(s) : '(会话已不存在)';
      if (!ok((label + ' ' + ALIAS[e.src] + ' ' + ALIAS[e.dst] + ' 转交 记录').toLowerCase())) continue;
      n++;
      const dstS = S.byKey.get(K(e.dst, e.dst_id));
      out.push({ group: '最近转交', label, sub: `${NAME[e.src]} → ${NAME[e.dst]} · ${relTime(e.ts)}`, icon: ic('db'), run: () => (dstS ? openReader(dstS, { from: 'home' }) : s ? openReader(s) : toast('会话已不存在', { err: true })) });
    }
    return out;
  }

  function openPalette(opts = {}) {
    if (S.job && !S.job.bg) return;
    closeMenu();
    const ctx = 'ctx' in opts ? opts.ctx : S.view === 'reader' && S.r ? S.r.item : S.focus ? S.byKey.get(S.focus) : null;
    S.pal = { q: opts.q || '', sel: 0, ctx: ctx || null, items: [] };
    const tok = S.pal.ctx ? `<span class="tok">${av(S.pal.ctx.source)}<span>${esc(dispTitle(S.pal.ctx))}</span></span>` : '';
    $('#overlay').innerHTML = `<div class="ov" data-act="palbg"><div class="pal">
<div class="pin">${ic('search')}${tok}<input id="palin" placeholder="${S.pal.ctx ? '输入命令,如:转交 dsh' : '搜索会话,或输入命令'}" spellcheck="false" autocomplete="off" value="${esc(S.pal.q)}"></div>
<div class="pg" id="pallist"></div>
<div class="pf"><span><span class="kb">↑</span><span class="kb">↓</span>选择</span><span><span class="kb">↵</span>执行</span><span><span class="kb">⌥↵</span>注入上下文</span><span><span class="kb">esc</span>关闭</span></div></div></div>`;
    const inp = $('#palin');
    inp.addEventListener('input', () => { S.pal.q = inp.value; S.pal.sel = 0; renderPalList(); });
    inp.addEventListener('keydown', palKey);
    inp.focus();
    inp.setSelectionRange(inp.value.length, inp.value.length);
    renderPalList();
    regions();
  }

  function renderPalList() {
    if (!S.pal) return;
    const items = (S.pal.items = palItems());
    if (S.pal.sel >= items.length) S.pal.sel = Math.max(0, items.length - 1);
    let h = '', g = null;
    items.forEach((it, i) => {
      if (it.group !== g) { g = it.group; h += `<h6>${esc(g)}</h6>`; }
      const toks = S.pal.q.trim().toLowerCase().split(/\s+/).filter(Boolean);
      h += `<button class="pr${i === S.pal.sel ? ' on' : ''}" data-act="palrun" data-i="${i}"><span class="ico${it.img ? ' i' : ''}">${it.icon || ''}</span><span class="lb">${markup(it.label, toks)}${it.sub ? `<small>${esc(it.sub)}</small>` : ''}</span>${it.kbd ? `<span class="k">${it.kbd.map((x) => `<span class="kb">${esc(x)}</span>`).join('')}</span>` : ''}</button>`;
    });
    const list = $('#pallist');
    list.innerHTML = h || '<div class="pnone">没有匹配的会话或命令</div>';
    const on = $('.pr.on', list);
    if (on) on.scrollIntoView({ block: 'nearest' });
  }

  function palKey(e) {
    if (!S.pal || e.isComposing || e.keyCode === 229) return;
    const n = S.pal.items.length;
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      if (!n) return;
      S.pal.sel = (S.pal.sel + (e.key === 'ArrowDown' ? 1 : -1) + n) % n;
      renderPalList();
    } else if (e.key === 'Enter') {
      e.preventDefault();
      runPal(S.pal.items[S.pal.sel], e.altKey);
    } else if (e.key === 'Escape') {
      e.preventDefault();
      closePalette();
    } else if (e.key === 'Backspace' && !e.target.value && S.pal.ctx) {
      e.preventDefault();
      openPalette({ ctx: null });
    } else if ((e.metaKey || e.ctrlKey) && (e.key === 'k' || e.key === 'K')) {
      e.preventDefault();
      closePalette();
    }
  }

  function runPal(it, alt) {
    if (!it) return;
    closePalette();
    it.run(alt);
  }

  function closePalette() {
    if (!S.pal) return;
    S.pal = null;
    $('#overlay').innerHTML = '';
    renderOverlay();
  }

  // ---------------------------------------------------------------- menus & toast
  function openMenu(x, y, items) {
    S.menu = items;
    const m = $('#menu');
    m.innerHTML = '<div class="menu" id="menuel">' + items.map((it, i) => (it === '-' ? '<hr>' : it.header
      ? `<div class="mh">${esc(it.header)}</div>`
      : `<button data-act="menuitem" data-i="${i}"${it.disabled ? ' disabled' : ''}>${it.icon || ''}<span>${esc(it.label)}</span>${it.n ? `<span class="n">${esc(it.n)}</span>` : ''}</button>`)).join('') + '</div>';
    const el = $('#menuel'), r = el.getBoundingClientRect();
    el.style.left = Math.max(8, Math.min(x, innerWidth - r.width - 8)) + 'px';
    el.style.top = (y + r.height > innerHeight - 8 ? Math.max(8, y - r.height) : y) + 'px';
  }
  function closeMenu() { if (S.menu) { S.menu = null; $('#menu').innerHTML = ''; } }

  function cardMenu(s) {
    const items = [{ label: '打开', icon: ic('doc'), run: () => openReader(s) }, '-', { header: '转交到' }];
    for (const a of AGENTS) {
      if (a === s.source) continue;
      const w = WRITABLE.includes(a);
      items.push({ label: NAME[a], icon: av(a), n: !w ? '只读' : !nativeOK(a) ? '注入' + (quitReq(a) ? ' · 需先退出' : '') : '原生写入', disabled: !w, run: () => startHandoff(s, a, 'native', '') });
    }
    items.push({ label: '以注入上下文转交…', icon: ic('swap'), run: () => openPalette({ ctx: s, q: '注入' }) });
    items.push('-');
    items.push({ label: s.archived ? '取消归档' : '归档', icon: ic(s.archived ? 'unarch' : 'arch'), n: '⌘E', run: () => toggleArchive(s) });
    items.push({ label: '复制会话 ID', icon: ic('copy'), run: () => copy(s.session_id, '已复制会话 ID') });
    if (s.cwd) {
      items.push({ label: '复制工作目录', icon: ic('copy'), run: () => copy(s.cwd, '已复制工作目录') });
      items.push({ label: '在 Finder 中显示工作目录', icon: ic('folder'), run: () => reveal(s.cwd) });
    }
    return items;
  }

  let toastTimer = 0;
  function toast(text, opt = {}) {
    clearTimeout(toastTimer);
    S.toastAction = opt.action || null;
    $('#toast').innerHTML = `<div class="toast${opt.err ? ' err' : ''}">${ic(opt.err ? 'warn' : 'check')}<span>${esc(text)}</span>${opt.action ? `<button data-act="toastact">${esc(opt.action.label)}</button>` : ''}</div>`;
    toastTimer = setTimeout(() => { $('#toast').innerHTML = ''; S.toastAction = null; }, opt.ms || 4200);
  }

  // ---------------------------------------------------------------- actions (event delegation)
  const ACTS = {
    palette: () => openPalette(),
    agent: (el) => setAgent(el.dataset.agent || null),
    lib: (el) => setLib(el.dataset.lib),
    layout: (el) => setLayout(el.dataset.v),
    older: () => setOlder(!S.older),
    reload: () => reloadData(true),
    setup: () => openSetup(false),
    setupck: (el) => {
      const st = S.setup, p = (S.plugins || []).find((x) => x.id === el.dataset.id);
      if (!st || st.saving || !p || (!p.available && !p.enabled)) return;
      if (st.picked.has(p.id)) st.picked.delete(p.id); else st.picked.add(p.id);
      st.err = '';
      renderOverlay();
    },
    setupsave: () => saveSetup(),
    settings: () => openSetup(false, 'agents'),
    setuptab: (el) => {
      const st = S.setup;
      if (!st || st.saving) return;
      st.tab = el.dataset.tab;
      renderOverlay();
      if (st.tab === 'about') loadAbout();
    },
    revealpath: (el) => reveal(el.dataset.path),
    copyrepo: (el) => copy(el.dataset.url, '已复制链接'),
    setupclose: () => closeSetup(),
    clearfilters: () => { S.agent = null; S.dir = null; resetScroll(); renderHome(); },
    dirclear: () => setDir(null),
    dirmenu: (el) => {
      const c = new Map();
      for (const s of S.lib === 'relay' ? S.history.map(relaySession).filter(Boolean) : libSessions()) {
        if (S.agent && s.source !== S.agent) continue;
        if (s.cwd) c.set(s.cwd, (c.get(s.cwd) || 0) + 1);
      }
      const top = [...c.entries()].sort((a, b) => b[1] - a[1]).slice(0, 14);
      const r = el.getBoundingClientRect();
      openMenu(r.left, r.bottom + 6, [{ label: '所有目录', icon: ic('stack'), n: '', run: () => setDir(null) }, '-',
        ...(top.length ? top.map(([d, n]) => ({ label: tailPath(d), icon: ic('folder'), n: String(n), run: () => setDir(d) })) : [{ label: '没有目录信息', disabled: true }])]);
    },
    sortmenu: (el) => {
      const r = el.getBoundingClientRect();
      openMenu(r.left, r.bottom + 6, [
        { label: '最近更新', icon: ic(S.sort === 'updated' ? 'check' : 'sort'), run: () => setSort('updated') },
        { label: '轮数最多', icon: ic(S.sort === 'turns' ? 'check' : 'sort'), run: () => setSort('turns') },
      ]);
    },
    pick: (el) => setFocus(el.dataset.key, false), // single click selects; double click opens (see dblclick)
    openrelay: (el) => {
      const e = S.history.find((x) => String(x.id) === el.dataset.id);
      if (!e) return;
      const s = S.byKey.get(K(e.dst, e.dst_id)) || S.byKey.get(K(e.src, e.src_id));
      if (s) openReader(s, { from: 'relay' }); else toast('两端的会话都已不存在', { err: true });
    },
    back: () => goHome(),
    retryshow: () => { if (S.r) openReader(S.r.item, { from: S.r.from }); },
    rarchive: () => S.r && toggleArchive(S.r.item),
    rcopycwd: () => S.r && S.r.item.cwd && copy(S.r.item.cwd, '已复制工作目录'),
    rmore: (el) => {
      if (!S.r) return;
      const s = S.r.item, r = el.getBoundingClientRect();
      openMenu(r.right - 230, r.bottom + 6, [
        { label: '复制会话 ID', icon: ic('copy'), run: () => copy(s.session_id, '已复制会话 ID') },
        { label: '在 Finder 中显示工作目录', icon: ic('folder'), disabled: !s.cwd, run: () => reveal(s.cwd) },
        { label: '在 Finder 中显示会话存储', icon: ic('db'), disabled: !s.path, run: () => reveal(s.path) },
        '-',
        { label: '用命令面板转交…', icon: ic('swap'), n: '⌘T', run: () => openPalette({ ctx: s, q: '转交 ' }) },
      ]);
    },
    target: (el) => { S.target = el.dataset.a; renderSide(); },
    mode: (el) => { if (nativeOK(S.target) || el.dataset.m !== 'native') S.mode = el.dataset.m; renderSide(); },
    cwdedit: () => { S.cwdEdit = true; renderSide(); },
    go: () => S.r && S.r.d && startHandoff(S.r.item, S.target, effMode(S.target, S.mode), S.cwd),
    turn: (el) => scrollToTurn(+el.dataset.k),
    think: (el) => { const b = el.nextElementSibling; el.classList.toggle('open'); if (b) b.hidden = !b.hidden; },
    tool: (el) => {
      const w = el.parentElement, ex = $('.tout', w);
      if (ex) { ex.remove(); return; }
      const b = S.r && S.r.d.messages[+el.dataset.m].blocks[+el.dataset.b];
      const out = (b && b.tool && b.tool.output) || '(没有输出)';
      w.insertAdjacentHTML('beforeend', `<pre class="tout sel">${esc(out)}</pre>`);
    },
    tmore: (el) => { $$('.trw[hidden]', el.parentElement).forEach((x) => { x.hidden = false; }); el.remove(); },
    qmore: (el) => { const q = el.previousElementSibling; if (q) q.classList.remove('clamp'); el.remove(); },
    copycode: (el) => { const pre = el.closest('.code').querySelector('pre'); copy(pre ? pre.textContent : '', '已复制代码'); },
    hist: (el) => {
      const e = S.history.find((x) => String(x.id) === el.dataset.id);
      if (!e) return;
      const s = el.dataset.dir === 'in' ? S.byKey.get(K(e.src, e.src_id)) : S.byKey.get(K(e.dst, e.dst_id));
      if (s) openReader(s, { from: S.r ? S.r.from : 'home' }); else toast('这个会话已经不存在了', { err: true });
    },
    jobbg: () => { if (S.job) { S.job.bg = true; renderOverlay(); toast('转交在后台继续,完成后会提醒你'); } },
    jobclose: () => closeJob(),
    jobopen: () => {
      const j = S.job, s = j && j.result && S.byKey.get(K(j.dst, j.result.id));
      closeJob();
      if (s) openReader(s, { from: 'home' });
    },
    jobinject: () => { const j = S.job; if (!j) return; closeJob(); startHandoff(j.item, j.dst, 'inject', ''); },
    jobretry: () => { const j = S.job; if (!j) return; closeJob(); startHandoff(j.item, j.dst, j.mode, ''); },
    copyid: () => S.job && S.job.result && copy(S.job.result.id, '已复制会话 ID'),
    copycmd: () => S.job && S.job.result && copy(resumeCmd(S.job.dst, S.job.result.id), '已复制命令'),
    revealbackup: () => S.job && S.job.result && S.job.result.backup && reveal(S.job.result.backup),
    palbg: (el, e) => { if (e.target === el) closePalette(); },
    palrun: (el, e) => runPal(S.pal && S.pal.items[+el.dataset.i], e.altKey),
    menuitem: (el) => {
      const it = S.menu && S.menu[+el.dataset.i];
      closeMenu();
      if (it && !it.disabled && it.run) it.run();
    },
    toastact: () => { const a = S.toastAction; $('#toast').innerHTML = ''; S.toastAction = null; if (a) a.run(); },
  };

  let swallowClick = false; // set when a drag starts; the click after that pointer release is ignored
  document.addEventListener('click', (e) => {
    if (swallowClick) { swallowClick = false; e.preventDefault(); e.stopPropagation(); return; }
    if (S.menu && !e.target.closest('.menu')) { closeMenu(); return; }
    const el = e.target.closest('[data-act]');
    if (!el || el.disabled) return;
    const fn = ACTS[el.dataset.act];
    if (fn) { e.preventDefault(); e.stopPropagation(); fn(el, e); }
  });

  document.addEventListener('mousemove', (e) => {
    if (!S.pal) return;
    const pr = e.target.closest('.pr');
    if (!pr) return;
    const i = +pr.dataset.i;
    if (i === S.pal.sel) return;
    S.pal.sel = i;
    $$('#pallist .pr.on').forEach((x) => x.classList.remove('on'));
    pr.classList.add('on');
  });

  document.addEventListener('dblclick', (e) => {
    if (S.view !== 'home' || S.pal || S.setup || S.menu || (S.job && !S.job.bg)) return;
    const card = e.target.closest('#scroll [data-key]');
    if (!card || e.target.closest('button')) return;
    const s = S.byKey.get(card.dataset.key);
    if (s) { e.preventDefault(); openReader(s); }
  });

  document.addEventListener('contextmenu', (e) => {
    const card = S.view === 'home' && e.target.closest('[data-key]');
    if (card) {
      e.preventDefault();
      const s = S.byKey.get(card.dataset.key);
      if (!s) return;
      setFocus(card.dataset.key, false);
      openMenu(e.clientX, e.clientY, cardMenu(s));
      return;
    }
    if (e.target.closest('.sel, input, textarea, .log')) return; // keep the native Copy menu on text
    e.preventDefault();
  });

  // ---------------------------------------------------------------- keyboard
  function homeKeys() { return $$('#scroll [data-key]').map((x) => x.dataset.key); }
  function setFocus(k, scroll = true) {
    S.focus = k;
    $$('#scroll .focus').forEach((x) => x.classList.remove('focus'));
    const el = k && $(`#scroll [data-key="${CSS.escape(k)}"]`);
    if (el) { el.classList.add('focus'); if (scroll) el.scrollIntoView({ block: 'nearest' }); }
  }
  function moveFocus(key) {
    const keys = homeKeys();
    if (!keys.length) return;
    let i = keys.indexOf(S.focus);
    let cols = 1;
    if (S.layout === 'grid') {
      const g = $('#scroll .grid'), c = g && g.querySelector('[data-key]');
      if (g && c) cols = Math.max(1, Math.round((g.clientWidth + 14) / (c.offsetWidth + 14)));
    }
    const step = { ArrowRight: 1, ArrowLeft: -1, ArrowDown: cols, ArrowUp: -cols }[key];
    i = i < 0 ? 0 : Math.min(keys.length - 1, Math.max(0, i + step));
    setFocus(keys[i]);
  }

  document.addEventListener('keydown', (e) => {
    if (e.isComposing || e.keyCode === 229) return;
    const mod = e.metaKey || e.ctrlKey, k = e.key, lk = k.length === 1 ? k.toLowerCase() : k;
    if (S.drag && S.drag.on && k === 'Escape') { e.preventDefault(); endDrag(false); return; }
    if (S.menu && k === 'Escape') { e.preventDefault(); closeMenu(); return; }
    if (S.setup) { if (k === 'Escape') { e.preventDefault(); closeSetup(); } return; }
    if (S.pal) { if (e.target.id !== 'palin') palKey(e); return; }
    if (S.job && !S.job.bg) {
      if (k === 'Escape' && S.job.status !== 'running') { e.preventDefault(); closeJob(); }
      else if (k === 'Enter' && S.job.status === 'done') { e.preventDefault(); ACTS.jobopen(); }
      return;
    }
    if (mod && (lk === 'k' || lk === 'f')) { e.preventDefault(); openPalette(); return; }
    if (mod && k === ',') { e.preventDefault(); openSetup(false, 'agents'); return; }
    if (mod && lk === 'r') { e.preventDefault(); reloadData(true); return; }
    const typing = e.target.closest && e.target.closest('input, textarea');
    if (typing) return;
    if (mod && /^[1-5]$/.test(k)) { e.preventDefault(); setAgent(k === '1' ? null : AGENTS[+k - 2]); return; }
    if (S.view === 'reader' && S.r) {
      if (k === 'Escape' || (mod && k === '[')) { e.preventDefault(); goHome(); }
      else if (mod && lk === 'e') { e.preventDefault(); toggleArchive(S.r.item); }
      else if (mod && k === 'Enter') { e.preventDefault(); ACTS.go(); }
      else if (mod && lk === 't') { e.preventDefault(); openPalette({ ctx: S.r.item, q: '转交 ' }); }
      return;
    }
    if (k.startsWith('Arrow')) { e.preventDefault(); moveFocus(k); return; }
    const fs = S.focus && S.byKey.get(S.focus);
    if (k === 'Enter' && fs) { e.preventDefault(); openReader(fs); }
    else if (mod && lk === 'e' && fs) { e.preventDefault(); toggleArchive(fs); }
    else if (mod && lk === 't') { e.preventDefault(); if (fs) openPalette({ ctx: fs, q: '转交 ' }); else toast('先选中一个会话(方向键或右键),再按 ⌘T'); }
    else if (k === 'Escape' && S.focus) { setFocus(null); }
  });

  // ---------------------------------------------------------------- drag a card onto the dock
  function dockHTML(s) {
    return '<div class="lbl"><b>拖到这里转交</b>松开即新建会话</div>' + AGENTS.map((a) => {
      const off = a === s.source || !WRITABLE.includes(a);
      const sub = a === s.source ? '当前来源' : !WRITABLE.includes(a) ? '只读来源' : !nativeOK(a) ? (quitReq(a) ? '<span class="h1">注入 · 需先退出</span><span class="h2">已退出则松开转交</span>' : '<span class="h1">注入上下文</span><span class="h2">松开以注入上下文</span>') : '<span class="h1">原生写入</span><span class="h2">松开以原生写入</span>';
      return `<div class="slot${off ? ' off' : ''}" data-a="${a}" style="--hc:${COLOR[a]}">${av(a)}<div><b>${esc(NAME[a])}</b><small>${sub}</small></div></div>`;
    }).join('') + '<div class="or">或 <span class="kb">⌘T</span></div>';
  }

  document.addEventListener('pointerdown', (e) => {
    if (e.button !== 0 || S.view !== 'home' || S.pal || (S.job && !S.job.bg)) return;
    const card = e.target.closest('#scroll [data-key]');
    if (!card || e.target.closest('button')) return;
    S.drag = { x: e.clientX, y: e.clientY, el: card, key: card.dataset.key, on: false, pid: e.pointerId, hot: null };
  });
  document.addEventListener('pointermove', (e) => {
    const d = S.drag;
    if (!d) return;
    if (!d.on) {
      if (Math.hypot(e.clientX - d.x, e.clientY - d.y) < 6) return;
      beginDrag(d, e);
    }
    d.g.style.left = Math.round(e.clientX - d.gw / 2) + 'px';
    // Float higher over the dock so the hovered slot's name stays readable.
    const lift = e.clientY > innerHeight - 120 ? 56 : 18;
    d.g.style.top = Math.round(Math.max(8, e.clientY - d.gh - lift)) + 'px';
    const hit = document.elementFromPoint(e.clientX, e.clientY);
    const slot = hit && hit.closest('.slot');
    const a = slot && !slot.classList.contains('off') ? slot.dataset.a : null;
    if (a !== d.hot) { d.hot = a; $$('#dock .slot').forEach((x) => x.classList.toggle('hot', x.dataset.a === a)); }
  });
  document.addEventListener('pointerup', () => {
    if (swallowClick) setTimeout(() => { swallowClick = false; }, 0); // the click (if any) fires before this runs
    const d = S.drag;
    if (!d) return;
    if (d.on) endDrag(true);
    else S.drag = null;
  });
  document.addEventListener('pointercancel', () => {
    swallowClick = false;
    if (S.drag) endDrag(false);
  });

  function beginDrag(d, e) {
    d.s = S.byKey.get(d.key);
    if (!d.s) { S.drag = null; return; }
    d.on = true;
    swallowClick = true;
    const s = d.s;
    const g = document.createElement('div');
    g.className = 'card ghost';
    g.innerHTML = `<div class="h">${av(s.source)}<b>${esc(NAME[s.source])}</b><span class="t">${s.message_count || 0} 轮</span></div><div class="ttl">${esc(dispTitle(s))}</div>`;
    document.body.appendChild(g);
    d.g = g;
    d.gw = g.offsetWidth;
    d.gh = g.offsetHeight;
    d.el.classList.add('hold');
    try { d.el.setPointerCapture(d.pid); } catch (err) { /* capture is best-effort */ }
    const dock = $('#dock');
    dock.innerHTML = dockHTML(d.s);
    dock.classList.add('show');
    document.body.style.cursor = 'grabbing';
    closeMenu();
  }

  function endDrag(drop) {
    const d = S.drag;
    S.drag = null;
    if (!d || !d.on) return;
    if (d.g) d.g.remove();
    d.el.classList.remove('hold');
    $('#dock').classList.remove('show');
    document.body.style.cursor = '';
    if (S.pendingRender) { S.pendingRender = false; soon(); }
    if (drop && d.hot) startHandoff(d.s, d.hot, 'native', '');
  }

  // ---------------------------------------------------------------- native window integration
  let regionRaf = 0, lastRegions = '';
  function regions() {
    if (!B.native || regionRaf) return;
    regionRaf = requestAnimationFrame(() => {
      regionRaf = 0;
      const R = (el) => { const r = el.getBoundingClientRect(); return [Math.round(r.left), Math.round(r.top), Math.round(r.width), Math.round(r.height)]; };
      const drag = [], nodrag = [];
      const covered = S.pal || (S.job && !S.job.bg);
      if (!covered) {
        for (const bar of $$('#home:not([hidden]) .tb, #reader:not([hidden]) .rtb')) {
          drag.push(R(bar));
          for (const c of bar.querySelectorAll('button, input, .cmd')) nodrag.push(R(c));
        }
      }
      const j = JSON.stringify({ drag, nodrag });
      if (j !== lastRegions) { lastRegions = j; B.dragRegions({ drag, nodrag }); }
    });
  }

  const readySent = {};
  function ready(view) {
    if (readySent[view]) return;
    readySent[view] = true;
    requestAnimationFrame(() => requestAnimationFrame(() => B.ready({ view })));
  }

  // ---------------------------------------------------------------- boot
  function boot() {
    document.body.classList.toggle('web', !B.native);
    prefs(false);
    renderHome();
    window.addEventListener('resize', regions);
    // Deep links (#/s/<agent>/<id>). setHash() uses replaceState, which does not fire this.
    window.addEventListener('hashchange', () => {
      const k = hashKey();
      if (!k) { goHome(); return; }
      const s = S.byKey.get(k);
      if (s && !(S.r && keyOf(S.r.item) === k)) openReader(s);
    });
    window.Baton = { refresh: () => reloadData(true), palette: () => openPalette(), settings: () => openSetup(false, 'agents'), about: () => openSetup(false, 'about'), state: S };
    const want = hashKey();
    loadPlugins().then((first) => (first ? openSetup(true) : reloadData())).then(() => {
      const s = want && S.byKey.get(want);
      if (s) openReader(s);
      else ready('home');
    });
  }

  boot();
})();
