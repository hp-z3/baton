"""Write a UIR Session into opencode v2 native SQLite store (session_v2 + session_message).
WAL-safe, single IMMEDIATE transaction, online backup first."""
import json, os, random, sqlite3, string, time
from ..uir import Session, Message, Block

DB = os.path.expanduser("~/.local/share/opencode/opencode.db")
BACKUP_DIR = os.path.expanduser("~/Library/Application Support/MultiAgentSync/backups")
VERSION = "2.2.5"
_B62 = string.digits + string.ascii_letters
_M48 = (1 << 48) - 1


def _rand(n):
    return "".join(random.choice(_B62) for _ in range(n))


class _Ids:
    """ids: <prefix>_<12 hex><14 base62>. msg ascending; ses bitwise-inverted (newest sorts first)."""
    def __init__(self, base_ms):
        self.base = base_ms * 4096
        self.n = 0

    def new(self, prefix):
        self.n += 1
        v = (self.base + self.n) & _M48
        if prefix == "ses":
            v = (~v) & _M48
        return f"{prefix}_{v:012x}{_rand(14)}"


def backup():
    from ._backup import prune  # retention applied after the new backup is created
    os.makedirs(BACKUP_DIR, exist_ok=True)
    dst = os.path.join(BACKUP_DIR, f"opencode-{int(time.time())}.db")
    src = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    out = sqlite3.connect(dst)
    with out:
        src.backup(out)
    out.close(); src.close()
    prune("opencode")
    return dst


def _project_id(c, cwd):
    r = c.execute("select id from project where worktree=?", (cwd,)).fetchone()
    return r[0] if r else "global"


def _tool_block(t, fallback_ms):
    start = t.start_ms or fallback_ms
    end = t.end_ms or start
    if t.status == "error":
        st = {"status": "error", "input": t.arguments,
              "error": {"type": "unknown", "message": t.output or ""}}
    else:
        st = {"status": "completed", "input": t.arguments,
              "content": [{"type": "text", "text": t.output or ""}],
              "metadata": {"status": "completed", "truncated": False, "exit": 0}}
    return {"type": "tool", "id": t.call_id or "call_" + _rand(20), "name": t.name, "executed": False,
            "time": {"created": start, "ran": start, "completed": end}, "state": st}


def write(sess: Session, mode: str = "native", cwd: str = None, make_backup: bool = True, title_prefix: str = ""):
    """mode: native (full history) | inject (single user message holding a transcript)."""
    bk = backup() if make_backup else None
    cwd = cwd or sess.meta.cwd or "/"
    now = int(time.time() * 1000)
    ids = _Ids(now)
    sid = ids.new("ses")
    msgs = sess.messages
    if mode == "inject":
        hdr = f"以下是从 {sess.meta.source} 转交过来的历史会话(原工作目录 {sess.meta.cwd}),请在此基础上继续:\n\n"
        msgs = [Message("user", [Block("text", hdr + sess.to_transcript())], now)]
    c = sqlite3.connect(DB, timeout=30)
    c.execute("pragma busy_timeout=30000")
    try:
        c.execute("begin immediate")
        pid = _project_id(c, cwd)
        slug = _rand(5).lower() + "-" + _rand(5).lower()
        title = (title_prefix + (sess.meta.title or "Imported session"))[:120]
        last_model = next((m for m in reversed(msgs) if m.role == "assistant" and m.model), None)
        model_js = json.dumps({"id": last_model.model, "providerID": last_model.provider or "opencode"}) if last_model else None
        c.execute("insert into session_v2(id,project_id,slug,directory,title,version,agent,model,time_created,time_updated) values(?,?,?,?,?,?,?,?,?,?)",
                  (sid, pid, slug, cwd, title, VERSION, "build", model_js, sess.meta.created_ms or now, now))
        seq = 0
        for m in msgs:
            t0 = m.time_ms or now
            if m.role == "user":
                text = "".join(b.text for b in m.blocks if b.kind == "text")
                d, typ = {"time": {"created": t0}, "text": text, "files": []}, "user"
            else:
                content = []
                for b in m.blocks:
                    if b.kind == "text":
                        content.append({"type": "text", "text": b.text})
                    elif b.kind == "reasoning":
                        content.append({"type": "reasoning", "text": b.text})
                    elif b.kind == "tool" and b.tool:
                        content.append(_tool_block(b.tool, t0))
                if not content:
                    continue
                d, typ = {"time": {"created": t0, "streamed": t0, "completed": t0}, "agent": "build",
                          "snapshot": {"start": "", "end": "", "files": []},
                          "model": {"id": m.model or "unknown", "providerID": m.provider or "opencode", "variant": "default"},
                          "content": content, "finish": "stop", "rawFinish": "stop", "cost": 0,
                          "tokens": {"input": 0, "output": 0, "reasoning": 0, "cache": {"read": 0, "write": 0}}}, "assistant"
            seq += 1
            c.execute("insert into session_message(id,session_id,type,seq,time_created,time_updated,data) values(?,?,?,?,?,?,?)",
                      (ids.new("msg"), sid, typ, seq, t0, t0, json.dumps(d, ensure_ascii=False)))
        c.commit()
    except Exception:
        c.rollback(); raise
    finally:
        c.close()
    return {"id": sid, "backup": bk, "mode": mode, "messages": seq}


def delete(session_id: str):
    """Remove a session we wrote (explicit child-first delete; FK cascade is off by default)."""
    c = sqlite3.connect(DB, timeout=30)
    c.execute("pragma busy_timeout=30000")
    c.execute("begin immediate")
    c.execute("delete from session_part where session_id=?", (session_id,))
    c.execute("delete from session_message where session_id=?", (session_id,))
    c.execute("delete from session_v2 where id=?", (session_id,))
    c.commit(); c.close()
