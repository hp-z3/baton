"""Write a UIR Session as a DSH v4 session (session.v4.jsonl.zstd). New session only; never touches existing ones."""
import json, os, subprocess, time, uuid
from ...uir import Session, Message, Block

ROOT = os.path.expanduser("~/.dsh/sessions")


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


def _tool_result_msg(call_id, text):
    return {"role": "tool", "source": {"kind": "tool", "callId": call_id}, "toolCallId": call_id,
            "content": [{"type": "text", "text": text or ""}]}


def write(sess: Session, mode: str = "native", cwd: str = None, make_backup: bool = True, title_prefix: str = ""):
    cwd = cwd or sess.meta.cwd or os.getcwd()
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
                  "usage": {"inputTokens": 0, "outputTokens": 0, "totalTokens": 0}})
            for cid, tc in results:
                s.add("tool/call", tm, {"turn": turn, "step": step, "callId": cid, "name": tc.name,
                                        "arguments": json.dumps(tc.arguments, ensure_ascii=False)})
                s.add("tool/result", tc.end_ms or tm, {"turn": turn, "step": step, "message": _tool_result_msg(cid, tc.output)})
            s.add("step/end", tm, {"turn": turn, "step": step})
    close_turn(now)
    s.add("session/end-seed", now, {})

    d = os.path.join(_dir_for_cwd(cwd), sid)
    os.makedirs(d, exist_ok=False)
    raw = "\n".join(json.dumps(x, ensure_ascii=False) for x in [head] + s.events) + "\n"
    tmp = os.path.join(d, "session.v4.jsonl")
    with open(tmp, "w", encoding="utf8") as f:
        f.write(raw)
    subprocess.run(["zstd", "-q", "--rm", tmp, "-o", os.path.join(d, "session.v4.jsonl.zstd")], check=True)
    return {"id": sid, "path": d, "backup": None, "backup_note": "new session dir only; nothing overwritten; rollback = delete()", "mode": mode, "messages": len(msgs)}


def delete(session_id: str):
    import glob, shutil
    for p in glob.glob(os.path.join(ROOT, "*", session_id)):
        assert os.path.basename(p) == session_id and p.startswith(ROOT)
        shutil.rmtree(p)
