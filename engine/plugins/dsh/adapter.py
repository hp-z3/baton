"""DSH adapter: ~/.dsh/sessions/--<cwd>--/session-<id>/session.v4.jsonl.zstd (read-only)."""
import glob, json, os, subprocess
from ...uir import Session, SessionMeta, Message, Block, ToolCall, make_excerpt

ROOT = os.path.expanduser("~/.dsh/sessions")


def available() -> bool:
    return os.path.isdir(ROOT)


def _events(path):
    raw = subprocess.run(["zstd", "-dc", path], capture_output=True).stdout.decode("utf8", "replace")
    for l in raw.splitlines():
        try:
            yield json.loads(l)
        except Exception:
            pass


def _text(content):
    out = []
    for c in content or []:
        if not isinstance(c, dict):
            continue
        if c.get("type") == "text":
            out.append(c.get("text", ""))
        elif c.get("type") == "tool-result":  # legacy (v0) nesting
            out.append(_text(c.get("content")))
    return "".join(out)


def _all_files():
    """One file per session dir; v4 preferred over legacy session.jsonl.zstd."""
    res = []
    for d in glob.glob(os.path.join(ROOT, "*", "session-*")):
        for n in ("session.v4.jsonl.zstd", "session.jsonl.zstd"):
            f = os.path.join(d, n)
            if os.path.exists(f):
                res.append(f)
                break
    return res


def native_archived_ids():
    """DSH keeps its own archive list in ~/.dsh/storages/workspace.json (read-only here)."""
    try:
        with open(os.path.expanduser("~/.dsh/storages/workspace.json")) as _f:
            w = json.load(_f)
        return set(w.get("global", {}).get("archivedSessionIds", []))
    except Exception:
        return set()


def _session_title(title_events, first_user):
    """Prefer the latest user-renamed or LLM-generated title. DSH's "fallback" titles are only the
    first prompt cut short (sometimes raw template text), so the first real user message beats them."""
    for t in reversed(title_events):
        title = (t.get("title") or "").strip()
        kind = (t.get("source") or {}).get("kind")
        # dsh_writer stores the handoff title ("[from <src>] …") as a fallback title; keep it.
        if title and (kind in ("user", "provider") or title.startswith("[from ")):
            return title
    return first_user.strip()[:60]


def _is_user_msg(e):
    return e.get("type") == "user/message" and (((e.get("data") or {}).get("source") or {}).get("kind") == "user")


def list_sessions(limit: int = 1000):
    arch = native_archived_ids()
    res = []
    for p in _all_files():
        # Decompress once and json-parse only the lines the list needs (most lines are stream chunks).
        lines = subprocess.run(["zstd", "-dc", p], capture_output=True).stdout.decode("utf8", "replace").splitlines()
        try:
            head = json.loads(lines[0])
        except Exception:
            continue
        n, first, titles = 0, "", []
        for l in lines[1:]:
            k = l[:80]
            if '"user/message"' not in k and '"session/title"' not in k:
                continue
            try:
                e = json.loads(l)
            except Exception:
                continue
            if _is_user_msg(e):
                n += 1
                if not first:
                    first = _text(e["data"].get("content", []))
            elif e.get("type") == "session/title":
                titles.append(e.get("data") or {})
        sid_ = head.get("id", "")
        m = SessionMeta("dsh", sid_, _session_title(titles, first), head.get("cwd", ""), head.get("createdAt"),
                        int(os.stat(p).st_mtime * 1000), sid_ in arch, n, p)
        m.excerpt = make_excerpt(first)
        res.append(m)
    res.sort(key=lambda m: m.updated_ms or 0, reverse=True)
    return res[:limit]


def find_path(session_id: str):
    for d in glob.glob(os.path.join(ROOT, "*", session_id)):
        for n in ("session.v4.jsonl.zstd", "session.jsonl.zstd"):
            f = os.path.join(d, n)
            if os.path.exists(f):
                return f
    return None


def load(session_id: str) -> Session:
    p = find_path(session_id)
    evs = list(_events(p))
    head = evs[0]
    meta = SessionMeta("dsh", head.get("id", session_id), "", head.get("cwd", ""), head.get("createdAt"),
                       int(os.stat(p).st_mtime * 1000), None, 0, p)
    msgs, calls, titles, first = [], {}, [], ""
    for e in evs:
        t, d = e.get("type"), e.get("data") or {}
        if t == "session/title":
            titles.append(d)
        elif t == "user/message":
            if (d.get("source") or {}).get("kind") != "user":
                continue
            txt = _text(d.get("content", []))
            if txt:
                msgs.append(Message("user", [Block("text", txt)], e.get("time"), raw_id=d.get("id")))
                first = first or txt
        elif t == "assistant/message":
            m = d.get("message", {})
            src = m.get("source") or {}
            mm = Message("assistant", [], e.get("time"), src.get("model"), src.get("provider"), raw_id=m.get("id"))
            for c in m.get("content", []):
                ct = c.get("type")
                if ct == "text":
                    mm.blocks.append(Block("text", c.get("text", "")))
                elif ct in ("thinking", "reasoning"):
                    mm.blocks.append(Block("reasoning", c.get("text") or c.get("thinking", "")))
                elif ct == "tool-call":
                    try:
                        args = json.loads(c.get("arguments") or "{}")
                    except Exception:
                        args = {"_raw": c.get("arguments")}
                    tc = ToolCall(c.get("id", ""), c.get("name", ""), args, None, "pending", e.get("time"))
                    calls[tc.call_id] = tc
                    mm.blocks.append(Block("tool", tool=tc))
            msgs.append(mm)
        elif t == "tool/result":
            m = d.get("message", {})
            cid = m.get("toolCallId") or (m.get("source") or {}).get("callId")
            if not cid:  # legacy: id lives on the tool-result block
                cid = next((c.get("toolCallId") for c in m.get("content", []) if isinstance(c, dict) and c.get("toolCallId")), None)
            tc = calls.get(cid)
            if tc:
                tc.output = _text(m.get("content", []))
                is_err = any(isinstance(c, dict) and c.get("isError") for c in m.get("content", []))
                tc.status = "error" if is_err else "completed"
                tc.end_ms = e.get("time")
    meta.title = _session_title(titles, first)
    meta.excerpt = make_excerpt(first)
    meta.message_count = len(msgs)
    return Session(meta, msgs)
