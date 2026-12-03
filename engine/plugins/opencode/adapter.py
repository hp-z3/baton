"""opencode adapter (v2 schema: session_v2 + session_message). Read-only.
Falls back to legacy v1 tables (session/message/part) for sessions not present in v2."""
import json, os, sqlite3
from ...uir import Session, SessionMeta, Message, Block, ToolCall, make_excerpt

DB = os.path.expanduser("~/.local/share/opencode/opencode.db")


def _conn():
    c = sqlite3.connect(f"file:{DB}?mode=ro", uri=True, timeout=5)
    c.row_factory = sqlite3.Row
    return c


def available() -> bool:
    return os.path.exists(DB)


def _model(js):
    try:
        m = json.loads(js) if isinstance(js, str) else (js or {})
        return m.get("id") or m.get("modelID"), m.get("providerID")
    except Exception:
        return None, None


def list_sessions(limit: int = 1000):
    c = _conn()
    out, seen = [], set()
    for r in c.execute(
        "select s.id,s.title,s.directory,s.time_created,s.time_updated,s.time_archived,"
        "(select count(*) from session_message m where m.session_id=s.id and m.type='user') n,"
        "(select json_extract(m.data,'$.text') from session_message m where m.session_id=s.id and m.type='user' "
        " order by m.seq limit 1) first_text "
        "from session_v2 s where s.parent_id is null order by s.time_updated desc limit ?", (limit,)):
        seen.add(r["id"])
        m = SessionMeta("opencode", r["id"], r["title"] or "", r["directory"], r["time_created"],
                        r["time_updated"], r["time_archived"] is not None, r["n"], DB)
        m.excerpt = make_excerpt(r["first_text"] or "")
        out.append(m)
    for r in c.execute(
        "select s.id,s.title,s.directory,s.time_created,s.time_updated,s.time_archived,"
        "(select count(*) from message m where m.session_id=s.id and json_extract(m.data,'$.role')='user') n "
        "from session s where s.parent_id is null order by s.time_updated desc limit ?", (limit,)):
        if r["id"] in seen:
            continue
        out.append(SessionMeta("opencode", r["id"], r["title"] or "", r["directory"], r["time_created"],
                               r["time_updated"], r["time_archived"] is not None, r["n"], DB))
    c.close()
    out.sort(key=lambda m: m.updated_ms or 0, reverse=True)
    return out[:limit]


def _tool_from_block(b):
    st = b.get("state") or {}
    out = st.get("content")
    if isinstance(out, list):
        out = "".join(x.get("text", "") for x in out if isinstance(x, dict) and x.get("type") == "text")
    elif out is None:
        out = st.get("output") or st.get("error")
    tm = st.get("time") or {}
    return ToolCall(b.get("id", ""), b.get("name", ""), st.get("input") or {}, out if isinstance(out, str) or out is None else json.dumps(out, ensure_ascii=False),
                    st.get("status", "completed"), tm.get("start"), tm.get("end"))


def load(session_id: str) -> Session:
    c = _conn()
    s = c.execute("select * from session_v2 where id=?", (session_id,)).fetchone()
    if s is None:
        c.close()
        return _load_v1(session_id)
    mid_, prov_ = _model(s["model"])
    meta = SessionMeta("opencode", s["id"], s["title"] or "", s["directory"], s["time_created"],
                       s["time_updated"], s["time_archived"] is not None, 0, DB)
    out = []
    for r in c.execute("select id,type,data from session_message where session_id=? order by seq", (session_id,)):
        d = json.loads(r["data"])
        t0 = (d.get("time") or {}).get("created")
        if r["type"] == "user":
            blocks = [Block("text", d.get("text", ""))]
            for f in d.get("files") or []:
                blocks.append(Block("file", extra={k: f.get(k) for k in f if k != "data"} | {"has_data": "data" in f}))
            out.append(Message("user", blocks, t0, raw_id=r["id"]))
        elif r["type"] == "assistant":
            m = d.get("model") or {}
            mm = Message("assistant", [], t0, m.get("id"), m.get("providerID"), d.get("agent"), r["id"])
            for b in d.get("content") or []:
                bt = b.get("type")
                if bt == "text":
                    mm.blocks.append(Block("text", b.get("text", "")))
                elif bt == "reasoning":
                    mm.blocks.append(Block("reasoning", b.get("text", "")))
                elif bt == "tool":
                    mm.blocks.append(Block("tool", tool=_tool_from_block(b)))
            out.append(mm)
        elif r["type"] == "compaction" and d.get("summary"):
            out.append(Message("user", [Block("text", "[earlier conversation summary]\n" + d["summary"])], t0, raw_id=r["id"]))
    c.close()
    meta.message_count = len(out)
    return Session(meta, out)


def _load_v1(session_id: str) -> Session:
    c = _conn()
    s = c.execute("select * from session where id=?", (session_id,)).fetchone()
    if s is None:
        raise KeyError(session_id)
    meta = SessionMeta("opencode", s["id"], s["title"], s["directory"], s["time_created"],
                       s["time_updated"], s["time_archived"] is not None, 0, DB)
    msgs = c.execute("select id,data from message where session_id=? order by time_created,id", (session_id,)).fetchall()
    parts = {}
    for p in c.execute("select message_id,data from part where session_id=? order by time_created,id", (session_id,)):
        parts.setdefault(p["message_id"], []).append(json.loads(p["data"]))
    c.close()
    out = []
    for m in msgs:
        d = json.loads(m["data"])
        mm = Message(role=d.get("role", "user"), time_ms=(d.get("time") or {}).get("created"), agent=d.get("agent"), raw_id=m["id"])
        mod = d.get("model") or {}
        mm.model = mod.get("modelID") or d.get("modelID")
        mm.provider = mod.get("providerID") or d.get("providerID")
        for p in parts.get(m["id"], []):
            t = p.get("type")
            if t == "text":
                mm.blocks.append(Block("text", p.get("text", "")))
            elif t == "reasoning":
                mm.blocks.append(Block("reasoning", p.get("text", "")))
            elif t == "tool":
                st = p.get("state") or {}
                tm = st.get("time") or {}
                o = st.get("output") if st.get("output") is not None else st.get("error")
                tc = ToolCall(p.get("callID", ""), p.get("tool", ""), st.get("input") or {},
                              o if isinstance(o, str) or o is None else json.dumps(o, ensure_ascii=False),
                              st.get("status", "completed"), tm.get("start"), tm.get("end"))
                mm.blocks.append(Block("tool", tool=tc))
        out.append(mm)
    meta.message_count = len(out)
    return Session(meta, out)
