"""Write a UIR Session as a DSH v4 session (session.v4.jsonl.zstd). New session only; never touches existing ones."""
import datetime, json, os, shutil, subprocess, time, uuid
from ...uir import Session, Message, Block
from ...paths import BACKUP_DIR, ensure_data_dir

ROOT = os.path.expanduser("~/.dsh/sessions")
WORKSPACES = os.path.expanduser("~/.dsh/storages/workspace.json")


def _dir_for_cwd(cwd: str) -> str:
    enc = "--" + cwd.strip("/").replace("/", "-") + "--"
    return os.path.join(ROOT, enc)


class _Seq:
    def __init__(self):
        self.n = -1
        self.events = []

    def add(self, typ, time_ms, data=None, **extra):
        self.n += 1
        e = {"type": typ, "seq": self.n, "time": int(time_ms), "data": data if data is not None else {}}
        e.update(extra)
        self.events.append(e)


def _iso_now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _registry_with(raw: str, sid: str, cwd: str = None):
    """Return the workspace registry text with `sid` listed under the workspace for `cwd`, or with `sid`
    removed everywhere when cwd is None. DSH shows a session only when a workspace's sessionIds names it,
    and it adds stored sessions to a workspace only on its very first start, so a handoff must register itself."""
    reg = json.loads(raw)
    if not reg.get("global", {}).get("initialized"):
        raise RuntimeError("DSH has not finished its first start yet, so its workspace registry is not ready")
    ws = reg["tables"]["workspaces"]
    now = _iso_now()
    if cwd is None:
        for rec in ws.values():
            if sid in rec["sessionIds"]:
                rec["sessionIds"].remove(sid)
                rec["updatedAt"] = now
    else:
        canonical = os.path.realpath(cwd)
        wid = next((k for k, v in ws.items() if os.path.realpath(v["path"]) == canonical), None)
        if wid is None:
            wid = str(uuid.uuid4())
            ws[wid] = {"path": canonical, "title": os.path.basename(canonical) or canonical,
                       "sessionIds": [], "createdAt": now, "updatedAt": now}
            reg["global"]["workspaceIds"].append(wid)
        rec = ws[wid]
        if sid not in rec["sessionIds"]:
            rec["sessionIds"].insert(0, sid)
            rec["updatedAt"] = now
    return json.dumps(reg, ensure_ascii=False, indent=2) + "\n"


def _write_registry(new_text: str, old_text: str, tag: str):
    """Replace the registry atomically. The previous file is kept under the Baton backups folder first."""
    ensure_data_dir()
    os.makedirs(BACKUP_DIR, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    with open(os.path.join(BACKUP_DIR, f"dsh-workspace-{tag}-{stamp}.json"), "w", encoding="utf8") as f:
        f.write(old_text)
    import glob  # keep the newest few registry backups, like the database backups
    kept = sorted(glob.glob(os.path.join(BACKUP_DIR, "dsh-workspace-*.json")), key=os.path.getmtime, reverse=True)
    for old in kept[4:]:
        os.remove(old)
    tmp = WORKSPACES + ".baton-tmp"
    with open(tmp, "w", encoding="utf8") as f:
        f.write(new_text)
    os.replace(tmp, WORKSPACES)


def _write_zstd_log(path, head, events):
    """DSH reads only the FIRST zstd frame to list a session, and that frame must hold exactly the header line.
    A log compressed as one frame is treated as corrupt and the session is silently skipped. So the header is
    compressed as its own frame, followed by the events as a second frame (`zstd -c a b` writes one frame per file)."""
    dump = lambda x: json.dumps(x, ensure_ascii=False)
    hdr, body = path + ".head.tmp", path + ".body.tmp"
    try:
        with open(hdr, "w", encoding="utf8") as f:
            f.write(dump(head) + "\n")
        with open(body, "w", encoding="utf8") as f:
            f.write("".join(dump(e) + "\n" for e in events))
        with open(path, "wb") as out:
            subprocess.run(["zstd", "-q", "-c", hdr, body], stdout=out, check=True)
    finally:
        for t in (hdr, body):
            if os.path.exists(t):
                os.remove(t)


def _tool_result_msg(call_id, text):
    return {"role": "tool", "id": str(uuid.uuid4()), "source": {"kind": "tool", "callId": call_id}, "toolCallId": call_id,
            "content": [{"type": "text", "text": text or ""}]}


def write(sess: Session, mode: str = "native", cwd: str = None, make_backup: bool = True, title_prefix: str = ""):
    cwd = cwd or sess.meta.cwd or os.getcwd()
    if not os.path.isdir(cwd):
        raise ValueError(f"目录不存在,DSH 不会在它下面显示会话: {cwd}")
    now = int(time.time() * 1000)
    sid = "session-" + str(uuid.uuid4())
    msgs = sess.messages
    if mode == "inject":
        hdr = f"以下是从 {sess.meta.source} 转交过来的历史会话(原工作目录 {sess.meta.cwd}),请在此基础上继续:\n\n"
        msgs = [Message("user", [Block("text", hdr + sess.to_transcript())], now)]
    s = _Seq()
    head = {"type": "session", "version": 4, "id": sid, "createdAt": sess.meta.created_ms or now, "cwd": cwd,
            "isSeeded": False, "delegationDepth": 0, "agentPreset": "standard"}
    t = now
    s.add("permission/preset", t, {"preset": "danger-full-access"})
    s.add("sandbox/mode", t, {"mode": "danger-full-access"})
    s.add("approval/policy", t, {"policy": "never"})
    turn, step, in_turn = 0, 0, False

    def close_turn(tm):
        nonlocal in_turn
        if in_turn:
            s.add("turn/end", tm, {"turn": turn, "reason": {"kind": "completed"}})
            in_turn = False

    titled = False
    for m in msgs:
        tm = m.time_ms or now
        if m.role == "user":
            close_turn(tm)
            text = "".join(b.text for b in m.blocks if b.kind == "text")
            if not text.strip():
                continue
            turn += 1; step = 0; in_turn = True
            s.add("user/message", tm, {"content": [{"type": "text", "text": text}],
                                       "source": {"kind": "user", "rpcId": str(uuid.uuid4()), "clientTimeZone": "Asia/Shanghai"},
                                       "role": "user", "id": str(uuid.uuid4())}, surfaceOp="append")
            if not titled:
                titled = True
                s.add("session/title", tm, {"title": (title_prefix + (sess.meta.title or text))[:60], "messageSeqs": [s.n],
                                            "source": {"kind": "fallback"}})
            s.add("turn/start", tm, {"turn": turn})
        else:
            if not in_turn:  # assistant output without a preceding user message
                turn += 1; step = 0; in_turn = True
                s.add("turn/start", tm, {"turn": turn})
            step += 1
            s.add("step/start", tm, {"turn": turn, "step": step})
            content, results = [], []
            for b in m.blocks:
                if b.kind == "text":
                    content.append({"type": "text", "text": b.text})
                elif b.kind == "reasoning":
                    content.append({"type": "reasoning", "text": b.text})
                elif b.kind == "tool" and b.tool:
                    cid = b.tool.call_id or "call_" + uuid.uuid4().hex[:24]
                    content.append({"type": "tool-call", "id": cid, "name": b.tool.name,
                                    "arguments": json.dumps(b.tool.arguments, ensure_ascii=False)})
                    results.append((cid, b.tool))
            if not content:
                s.add("step/end", tm, {"turn": turn, "step": step})
                continue
            s.add("assistant/message", tm, {"turn": turn, "step": step,
                  "message": {"role": "assistant", "content": content,
                              "source": {"kind": "model", "provider": m.provider or "imported", "model": m.model or "unknown"},
                              "id": str(uuid.uuid4())},
                  "usage": {"inputTokens": 0, "outputTokens": 0, "totalTokens": 0},
                  "stream": []}, surfaceOp="append")
            for cid, tc in results:
                s.add("tool/call", tm, {"turn": turn, "step": step, "callId": cid, "name": tc.name,
                                        "arguments": json.dumps(tc.arguments, ensure_ascii=False)})
                s.add("tool/result", tc.end_ms or tm, {"turn": turn, "step": step, "message": _tool_result_msg(cid, tc.output)}, surfaceOp="append")
            s.add("step/end", tm, {"turn": turn, "step": step})
    close_turn(now)
    s.add("session/end-seed", now, {})

    with open(WORKSPACES, encoding="utf8") as f:
        old_reg = f.read()
    new_reg = _registry_with(old_reg, sid, cwd)  # fails before anything is written when DSH is not ready

    d = os.path.join(_dir_for_cwd(cwd), sid)
    os.makedirs(d, exist_ok=False)
    try:
        _write_zstd_log(os.path.join(d, "session.v4.jsonl.zstd"), head, s.events)
        _write_registry(new_reg, old_reg, "register")
    except Exception:
        shutil.rmtree(d, ignore_errors=True)  # never leave a session DSH cannot show
        raise
    return {"id": sid, "path": d, "backup": None, "backup_note": "new session dir only; nothing overwritten; rollback = delete()", "mode": mode, "messages": len(msgs)}


def delete(session_id: str):
    import glob
    for p in glob.glob(os.path.join(ROOT, "*", session_id)):
        assert os.path.basename(p) == session_id and p.startswith(ROOT)
        shutil.rmtree(p)
    if os.path.exists(WORKSPACES):
        with open(WORKSPACES, encoding="utf8") as f:
            old_reg = f.read()
        if session_id in old_reg:
            _write_registry(_registry_with(old_reg, session_id, None), old_reg, "unregister")
