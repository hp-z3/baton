"""WorkBuddy adapter: ~/.workbuddy/projects/<cwd>/<id>.jsonl (read-only)."""
import glob, json, os, re
from ...uir import Session, SessionMeta, Message, Block, ToolCall, make_excerpt

ROOT = os.path.expanduser("~/.workbuddy/projects")
DB = os.path.expanduser("~/.workbuddy/workbuddy.db")


def _db_rows():
    """id -> (title, status, deleted_at). Read-only; empty dict if the DB is unavailable."""
    import sqlite3
    try:
        c = sqlite3.connect(f"file:{DB}?mode=ro", uri=True, timeout=5)
        rows = {r[0]: (r[1] or r[2] or "", r[3], r[4]) for r in c.execute(
            "select id, custom_title, title, status, deleted_at from sessions")}
        c.close()
        return rows
    except Exception:
        return {}
Q = re.compile(r"<user_query>(.*?)</user_query>", re.S)


def available() -> bool:
    return os.path.isdir(ROOT)


def _lines(path):
    with open(path, encoding="utf8", errors="replace") as f:
        for l in f:
            try:
                yield json.loads(l)
            except Exception:
                pass


def _user_text(content):
    txt = "".join(c.get("text", "") for c in content if isinstance(c, dict))
    m = Q.search(txt)
    if m:
        return m.group(1).strip()
    if txt.lstrip().startswith(("<system-reminder", "<task-notification")):
        return ""
    return txt.strip()


def _out_text(o):
    if isinstance(o, dict):
        return o.get("text") if isinstance(o.get("text"), str) else json.dumps(o, ensure_ascii=False)
    return o if isinstance(o, str) else json.dumps(o, ensure_ascii=False)


def list_sessions(limit: int = 1000):
    res = []
    db = _db_rows()
    files = glob.glob(os.path.join(ROOT, "*", "*.jsonl"))
    files.sort(key=os.path.getmtime, reverse=True)
    for p in files[:limit]:
        sid = os.path.basename(p)[:-6]
        title, cwd, created, n, first = "", "", None, 0, ""
        for o in _lines(p):
            t = o.get("type")
            if t == "ai-title" and not title:
                title = o.get("aiTitle", "")
            if not cwd and o.get("cwd"):
                cwd = o["cwd"]
            if created is None and o.get("timestamp"):
                created = o["timestamp"]
            if t == "message" and o.get("role") == "user":
                txt = _user_text(o.get("content", []))
                if txt:
                    n += 1
                    first = first or txt
        row = db.get(sid)
        if row and row[2]:  # deleted in WorkBuddy itself
            continue
        if row and row[0]:
            title = row[0]
        m = SessionMeta("workbuddy", sid, title, cwd, created, int(os.path.getmtime(p) * 1000),
                        (row[1] == "archived") if row else None, n, p)
        m.excerpt = make_excerpt(first)
        res.append(m)
    return res


def find_path(sid):
    g = glob.glob(os.path.join(ROOT, "*", sid + ".jsonl"))
    return g[0] if g else None


def load(session_id: str) -> Session:
    p = find_path(session_id)
    meta = SessionMeta("workbuddy", session_id, "", "", None, int(os.path.getmtime(p) * 1000), None, 0, p)
    msgs, calls, pend_reason, cur = [], {}, [], None
    for o in _lines(p):
        t = o.get("type")
        pd = o.get("providerData") or {}
        meta.cwd = meta.cwd or o.get("cwd", "")
        if meta.created_ms is None and o.get("timestamp"):
            meta.created_ms = o["timestamp"]
        if t == "ai-title":
            meta.title = meta.title or o.get("aiTitle", "")
        elif t == "message" and o.get("role") == "user":
            txt = _user_text(o.get("content", []))
            if txt:
                msgs.append(Message("user", [Block("text", txt)], o.get("timestamp"), raw_id=o.get("id")))
                cur = None
        elif t in ("reasoning", "message", "function_call"):
            if t == "message" and o.get("role") != "assistant":
                continue
            key = pd.get("messageId") or pd.get("conversationRequestId")
            if cur is None or cur[0] != key:
                mm = Message("assistant", [], o.get("timestamp"), pd.get("model"), None, pd.get("agent"), o.get("id"))
                msgs.append(mm)
                cur = (key, mm)
            mm = cur[1]
            if t == "reasoning":
                txt = "".join(c.get("text", "") for c in o.get("rawContent", []) if isinstance(c, dict))
                if txt:
                    mm.blocks.append(Block("reasoning", txt))
            elif t == "message":
                txt = "".join(c.get("text", "") for c in o.get("content", []) if isinstance(c, dict))
                if txt:
                    mm.blocks.append(Block("text", txt))
            else:
                try:
                    args = json.loads(o.get("arguments") or "{}")
                except Exception:
                    args = {"_raw": o.get("arguments")}
                tc = ToolCall(o.get("callId", ""), o.get("name", ""), args, None, "pending", o.get("timestamp"))
                calls[tc.call_id] = tc
                mm.blocks.append(Block("tool", tool=tc))
        elif t == "function_call_result":
            tc = calls.get(o.get("callId"))
            if tc:
                tc.output = _out_text(o.get("output"))
                tc.status = o.get("status", "completed")
                tc.end_ms = o.get("timestamp")
    meta.message_count = len(msgs)
    return Session(meta, msgs)
