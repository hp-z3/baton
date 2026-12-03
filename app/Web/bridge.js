/* Engine bridge. Inside the app, talks to Swift through the "engine" WKScriptMessageHandlerWithReply;
   in a normal browser (tools/dev_server.py), talks to the same Python CLI over localhost HTTP. */
(function () {
  'use strict';
  const mh = window.webkit && window.webkit.messageHandlers;
  const wk = mh && mh.engine;
  const native = !!wk;
  const listeners = {};
  let seq = 0;

  // Swift calls this for every handoff progress event: {job, event}.
  window.__agentSyncEvent = function (msg) {
    const f = msg && listeners[msg.job];
    if (f) f(msg.event);
  };

  function parse(text) {
    try { return JSON.parse(text); }
    catch (e) { throw new Error(String(text || '').slice(0, 600) || 'engine returned no output'); }
  }

  async function post(path, body) {
    const r = await fetch(path, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
    });
    return r;
  }

  async function engine(args) {
    if (native) return parse(await wk.postMessage({ op: 'engine', args }));
    const r = await post('/api/engine', { args });
    return parse(await r.text());
  }

  async function handoff(args, onEvent) {
    if (native) {
      const job = 'j' + (++seq);
      listeners[job] = onEvent;
      try { return parse(await wk.postMessage({ op: 'handoff', args, job })); }
      finally { delete listeners[job]; }
    }
    const r = await post('/api/handoff', { args });
    if (!r.body) return parse(await r.text());
    const reader = r.body.getReader();
    const dec = new TextDecoder();
    let buf = '', result = null, error = null;
    const line = (l) => {
      if (!l.trim()) return;
      const m = JSON.parse(l);
      if (m.event) onEvent(m.event);
      else if ('result' in m) result = m.result;
      else if (m.error) error = m.error;
    };
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += dec.decode(value, { stream: true });
      let i;
      while ((i = buf.indexOf('\n')) >= 0) { line(buf.slice(0, i)); buf = buf.slice(i + 1); }
    }
    line(buf);
    if (result) return result;
    throw new Error(error || 'handoff returned no result');
  }

  async function copy(text) {
    if (native) return wk.postMessage({ op: 'copy', text: String(text) });
    return navigator.clipboard.writeText(String(text));
  }

  async function reveal(path) {
    if (native) return wk.postMessage({ op: 'reveal', path: String(path) });
    const r = await post('/api/reveal', { path: String(path) });
    if (!r.ok) throw new Error(await r.text());
  }

  function dragRegions(regions) { if (native) wk.postMessage({ op: 'dragRegions', ...regions }).catch(() => {}); }
  function ready(info) { if (native) wk.postMessage({ op: 'ready', ...info }).catch(() => {}); }

  window.AS_BRIDGE = { native, engine, handoff, copy, reveal, dragRegions, ready };
})();
