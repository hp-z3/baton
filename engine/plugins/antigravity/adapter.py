"""Antigravity adapter (read-only export).
Index: ~/.gemini/antigravity/conversation_summaries.db
Body:  ~/.gemini/antigravity/conversations/<id>.db  (table steps, protobuf step_payload, no schema)
step_type: 14 user input, 15 model turn, 132 tool result, 101 system notice (ignored).
"""
import datetime, json, os, sqlite3, unicodedata
from urllib.parse import unquote
from ...uir import Session, SessionMeta, Message, Block, ToolCall, make_excerpt

BASE = os.path.expanduser("~/.gemini/antigravity")
SUMMARY_DB = os.path.join(BASE, "conversation_summaries.db")
CONV_DIR = os.path.join(BASE, "conversations")


def available() -> bool:
    return os.path.exists(SUMMARY_DB)


# ---------- minimal schema-less protobuf decoder ----------
def _varint(b, i):
    r = s = 0
    while True:
        x = b[i]; i += 1
        r |= (x & 0x7F) << s
        if not x & 0x80:
            return r, i
        s += 7


def _parse(b):
    """-> list of (field, wire_kind, value) or None if b is not a valid message."""
    out, i = [], 0
    try:
        while i < len(b):
            k, i = _varint(b, i)
            f, w = k >> 3, k & 7
            if f == 0:
                return None
            if w == 0:
                v, i = _varint(b, i); out.append((f, "v", v))
            elif w == 2:
                n, i = _varint(b, i)
                if i + n > len(b):
                    return None
                out.append((f, "b", b[i:i + n])); i += n
            elif w == 1:
                i += 8
            elif w == 5:
                i += 4
            else:
                return None
    except Exception:
        return None
    return out


def _text(v):
    try:
        s = v.decode("utf8")
    except Exception:
        return None
    # Private-use chars (category Co, e.g. icon-font glyphs pasted into chat) are not
    # "printable" per str.isprintable() but are valid user text; reject only controls.
    if s and all(c.isprintable() or c in "\n\t\r" or unicodedata.category(c) == "Co" for c in s):
        return s
    return None


def _get(b, *path):
    """First value at nested field path (bytes for the last hop), or None."""
    cur = b
    for f in path:
        p = _parse(cur) if isinstance(cur, (bytes, bytearray)) else None
        if not p:
            return None
        nxt = next((v for ff, t, v in p if ff == f and t in ("b", "v")), None)
        if nxt is None:
            return None
        cur = nxt
    return cur


def _all(b, f):
    p = _parse(b) or []
    return [v for ff, t, v in p if ff == f and t == "b"]


def _ts_ms(b, *path):
    """google.protobuf.Timestamp at path -> ms."""
    ts = _get(b, *path)
    if not isinstance(ts, (bytes, bytearray)):
        return None
    p = {f: v for f, t, v in (_parse(ts) or []) if t == "v"}
    return int(p.get(1, 0)) * 1000 + int(p.get(2, 0)) // 1_000_000 if 1 in p else None


def _iso_ms(s):
    try:
        return int(datetime.datetime.fromisoformat(s.replace(" ", "T")).timestamp() * 1000)
    except Exception:
        return None


def _cwd(ws):
    try:
        for u in json.loads(ws or "[]"):
            if u.startswith("file://"):
                return unquote(u[7:])
    except Exception:
        pass
    return ""


def _user_turns(path, fallback):
    """(user turn count, first user text) from one conversation DB."""
    try:
        c = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
        n = c.execute("select count(*) from steps where step_type=14").fetchone()[0]
        first = ""
        for (pl,) in c.execute("select step_payload from steps where step_type=14 order by idx limit 3"):
            if isinstance(pl, (bytes, bytearray)):
                first = _text(_get(pl, 19, 2) or b"") or ""
                if first.strip():
                    break
        c.close()
        return n, first
    except Exception:
        return fallback, ""


def list_sessions(limit: int = 1000):
    c = sqlite3.connect(f"file:{SUMMARY_DB}?mode=ro", uri=True, timeout=5)
    out = []
    for cid, title, preview, n, mod, ws in c.execute(
        "select conversation_id,title,preview,step_count,last_modified_time,workspace_uris "
        "from conversation_summaries where parent_conversation_id='' order by last_modified_time desc limit ?", (limit,)):
        path = os.path.join(CONV_DIR, cid + ".db")
        if not os.path.exists(path):
            continue
        turns, first = _user_turns(path, n)
        m = SessionMeta("antigravity", cid, title or preview or "", _cwd(ws), None, _iso_ms(mod), None, turns, path)
        m.excerpt = make_excerpt(first or preview or "")
        out.append(m)
    c.close()
    return out


def _steps(sid):
    p = os.path.join(CONV_DIR, sid + ".db")
    c = sqlite3.connect(f"file:{p}?mode=ro", uri=True, timeout=5)
    rows = c.execute("select idx,step_type,step_payload from steps order by idx").fetchall()
    c.close()
    return rows


_PATH_RE = r'''/Users/[^\s"',:，。\\]+'''


def _infer_cwd(msgs):
    """workspace_uris can be empty: fall back to an existing directory mentioned in tool args / user text."""
    import re
    cands = []
    for m in msgs:
        for b in m.blocks:
            if b.kind == "tool" and b.tool:
                cands += re.findall(_PATH_RE, json.dumps(b.tool.arguments, ensure_ascii=False))
            elif b.kind == "text" and m.role == "user":
                cands += re.findall(_PATH_RE, b.text)
    for c in cands:
        if "/.gemini/" in c or c.endswith("/.gemini"):
            continue  # Antigravity's own scratch/brain dirs, not the user's project
        p = c.rstrip("/")
        while p and not os.path.isdir(p):
            p = os.path.dirname(p)
            if p in ("/Users", "/"):
                p = ""
        if p and p.count("/") >= 3:
            return p
    return ""


def load(session_id: str) -> Session:
    meta = next((m for m in list_sessions(100000) if m.session_id == session_id), None)
    if meta is None:
        meta = SessionMeta("antigravity", session_id, path=os.path.join(CONV_DIR, session_id + ".db"))
    msgs, calls, cur = [], {}, None
    for idx, st, pl in _steps(session_id):
        if not isinstance(pl, (bytes, bytearray)):
            continue
        t = _ts_ms(pl, 5, 1)
        if st == 14:
            txt = _text(_get(pl, 19, 2) or b"") or ""
            if txt.strip():
                msgs.append(Message("user", [Block("text", txt)], t, raw_id=str(idx)))
            cur = None
        elif st == 15:
            m = Message("assistant", [], t, raw_id=str(idx), agent="antigravity")
            think = _text(_get(pl, 20, 3) or b"")
            if think:
                m.blocks.append(Block("reasoning", think))
            ans = _text(_get(pl, 20, 8) or b"") or _text(_get(pl, 20, 1) or b"")
            if ans:
                m.blocks.append(Block("text", ans))
            call = _get(pl, 20, 7)
            if isinstance(call, (bytes, bytearray)):
                cid = _text(_get(call, 1) or b"") or f"call_{idx}"
                name = _text(_get(call, 2) or b"") or "tool"
                raw = _text(_get(call, 3) or b"") or "{}"
                try:
                    args = json.loads(raw)
                except Exception:
                    args = {"raw": raw}
                tc = ToolCall(cid, name, args, None, "pending", t, None)
                calls[cid] = tc
                m.blocks.append(Block("tool", tool=tc))
            if m.blocks:
                msgs.append(m)
        elif st == 132:
            cid = _text(_get(pl, 5, 4, 1) or b"")
            out = _text(_get(pl, 140, 2, 1) or b"")
            tc = calls.get(cid)
            if tc is not None:
                tc.output = out
                tc.end_ms = t
                tc.status = "error" if out and "exited with code " in out and "exited with code 0" not in out else "completed"
    if not meta.cwd:
        meta.cwd = _infer_cwd(msgs)
    if msgs:
        meta.created_ms = meta.created_ms or msgs[0].time_ms
    meta.message_count = len(msgs)
    return Session(meta, msgs)
