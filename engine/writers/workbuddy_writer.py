"""Write a UIR Session as a WorkBuddy session: projects/<cwd>/<id>.jsonl (+rollback) and a row in workbuddy.db.
Does NOT touch edge-sync-mapping (cloud sync) or the sidebar snapshot cache."""
import json, os, shutil, sqlite3, time, uuid
from ..uir import Session, Message, Block

ROOT = os.path.expanduser("~/.workbuddy/projects")
DB = os.path.expanduser("~/.workbuddy/workbuddy.db")
BACKUP_DIR = os.path.expanduser("~/Library/Application Support/MultiAgentSync/backups")


def _enc(cwd):
    return cwd.strip("/").replace("/", "-")


def _uid7(ms):
    """UUIDv7-like id (time-ordered), matching WorkBuddy's id style."""
    h = f"{ms:012x}"
    r = uuid.uuid4().hex
    return f"{h[:8]}-{h[8:12]}-7{r[:3]}-{r[3:7]}-{r[7:19]}"


def backup_db():
    from ._backup import prune  # retention applied after the new backup is created
    os.makedirs(BACKUP_DIR, exist_ok=True)
    dst = os.path.join(BACKUP_DIR, f"workbuddy-{int(time.time())}.db")
    src = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    out = sqlite3.connect(dst)
    with out:
        src.backup(out)
    out.close(); src.close()
    prune("workbuddy")
    return dst


def _user_id():
    c = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    r = c.execute("select user_id from sessions order by updated_at desc limit 1").fetchone()
    c.close()
    return r[0] if r else "local"


def write(sess: Session, mode: str = "native", cwd: str = None, make_backup: bool = True, title_prefix: str = ""):
    cwd = cwd or sess.meta.cwd or os.getcwd()
    now = int(time.time() * 1000)
    sid = str(uuid.uuid4())
    msgs = sess.messages
    if mode == "inject":
        hdr = f"以下是从 {sess.meta.source} 转交过来的历史会话(原工作目录 {sess.meta.cwd}),请在此基础上继续:\n\n"
        msgs = [Message("user", [Block("text", hdr + sess.to_transcript())], now)]
    title = (title_prefix + (sess.meta.title or "Imported session"))[:80]
    lines = []

    def add(o):
        o.setdefault("sessionId", sid); o.setdefault("cwd", cwd)
        lines.append(o)

    add({"type": "session-meta", "id": _uid7(now), "timestamp": now, "meta": {"codebuddy.ai/hostKind": "unopted"}})
    add({"type": "ai-title", "id": str(uuid.uuid4()), "timestamp": now, "aiTitle": title})
    parent, req, step, t = None, None, 0, now
    for m in msgs:
        t = m.time_ms or t
        if m.role == "user":
            text = "".join(b.text for b in m.blocks if b.kind == "text")
            if not text.strip():
                continue
            req = uuid.uuid4().hex; step = 0
            mid = _uid7(t)
            add({"id": mid, "timestamp": t, "type": "message", "role": "user",
                 "content": [{"type": "input_text", "text": f"<user_query>{text}</user_query>"}],
                 "providerData": {"startsNewUserRequest": True, "agent": "cli", "conversationRequestId": req},
                 "__codebuddyLocal": {"sensitiveUserInputReviewed": True}})
            parent = mid
        else:
            if req is None:
                req = uuid.uuid4().hex
            step += 1
            pd = {"conversationRequestId": req, "messageId": uuid.uuid4().hex, "stepSeq": step,
                  "model": m.model or "unknown", "requestModelId": m.model or "unknown", "agent": "cli"}
            for b in m.blocks:
                if b.kind == "reasoning":
                    rid = _uid7(t)
                    add({"id": rid, "parentId": parent, "timestamp": t, "type": "reasoning", "providerData": pd,
                         "content": [], "rawContent": [{"type": "reasoning_text", "text": b.text}]})
                    parent = rid
                elif b.kind == "text":
                    aid = _uid7(t)
                    add({"id": aid, "parentId": parent, "timestamp": t, "type": "message", "role": "assistant",
                         "providerData": pd, "status": "completed",
                         "content": [{"type": "output_text", "text": b.text, "providerData": {"annotations": []}}]})
                    parent = aid
                elif b.kind == "tool" and b.tool:
                    fid = _uid7(t)
                    cid = b.tool.call_id or "call_" + uuid.uuid4().hex[:24]
                    add({"id": fid, "parentId": parent, "timestamp": t, "type": "function_call", "providerData": pd,
                         "callId": cid, "name": b.tool.name, "arguments": json.dumps(b.tool.arguments, ensure_ascii=False)})
                    rid = _uid7(b.tool.end_ms or t)
                    add({"id": rid, "parentId": fid, "timestamp": b.tool.end_ms or t, "type": "function_call_result",
                         "name": b.tool.name, "callId": cid, "status": "completed" if b.tool.status != "error" else "incomplete",
                         "output": {"type": "text", "text": b.tool.output or ""}, "providerData": pd})
                    parent = rid

    d = os.path.join(ROOT, _enc(cwd))
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, sid + ".jsonl")
    with open(path, "w", encoding="utf8") as f:
        for o in lines:
            f.write(json.dumps(o, ensure_ascii=False) + "\n")
    if req:
        with open(os.path.join(d, sid + ".file-rollback.ndjson"), "w") as f:
            f.write(json.dumps({"v": 1, "requestId": req, "commitSeq": 1,
                                "ca": time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(now / 1000))}) + "\n")
    bk = backup_db() if make_backup else None
    c = sqlite3.connect(DB, timeout=30)
    c.execute("pragma busy_timeout=30000")
    try:
        c.execute("begin immediate")
        c.execute("insert into sessions(id,cwd,user_id,title,status,created_at,updated_at,last_activity_at,is_playground,source_mode,mode,transport,unread) "
                  "values(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (sid, cwd, _user_id(), title, "completed", sess.meta.created_ms or now, now, now, 0, "craft", "craft", "local", 0))
        c.commit()
    except Exception:
        c.rollback(); raise
    finally:
        c.close()
    return {"id": sid, "path": path, "backup": bk, "mode": mode, "messages": len(msgs)}


def delete(session_id: str):
    import glob
    for p in glob.glob(os.path.join(ROOT, "*", session_id + ".*")):
        assert os.path.basename(p).startswith(session_id)
        os.remove(p)
    c = sqlite3.connect(DB, timeout=30)
    c.execute("delete from sessions where id=?", (session_id,)); c.commit(); c.close()
