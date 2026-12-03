"""Write a UIR Session into Antigravity as a new conversation (inject mode only).

Creates conversations/<id>.db (WAL, user_version=1, same schema as an existing conversation) with one user step
carrying the transcript, trajectory metadata, a conversation_summaries row with raw_summary, and an entry appended
to the hub index agyhub_summaries_proto.pb. Refuses to run while Antigravity is open. Never modifies existing
conversations.
Native write is not supported: the step payloads are protobuf with undocumented fields, so `write(mode="native")`
raises and the CLI falls back to inject.
"""
import datetime, json, os, sqlite3, time, uuid
from ..uir import Session, Message, Block
from ..paths import BACKUP_DIR, ensure_data_dir

BASE = os.path.expanduser("~/.gemini/antigravity")
SUMMARY_DB = os.path.join(BASE, "conversation_summaries.db")
CONV_DIR = os.path.join(BASE, "conversations")
USER_STEP = 14
NATIVE = False  # step payloads are undocumented protobuf: only inject mode is written


def _varint(n):
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def _key(field, wire):
    return _varint((field << 3) | wire)


def _v(field, n):
    return _key(field, 0) + _varint(n)


def _b(field, data: bytes):
    return _key(field, 2) + _varint(len(data)) + data


def _step_payload(text: str, now_ms: int, traj: str = "", cid: str = "") -> bytes:
    """User step shaped like a native one: text appears in 19.2 and 19.3.1; 5 carries ids linking to the trajectory."""
    t = text.encode("utf8")
    ts = _b(1, _v(1, now_ms // 1000) + _v(2, (now_ms % 1000) * 1_000_000)) + _v(3, 4)
    ts += _b(12, str(uuid.uuid4()).encode()) + _b(20, _b(1, traj.encode()) + _b(4, cid.encode()))
    body = _b(2, t) + _b(3, _b(1, t)) + _b(4, b"") + _b(19, str(uuid.uuid4()).encode())
    return _v(1, USER_STEP) + _v(4, 3) + _b(5, ts) + _b(19, body)


def _ts(ms):
    return _v(1, ms // 1000) + _v(2, (ms % 1000) * 1_000_000)


def _project_for(cwd):
    """Reuse the project id Antigravity already assigned to this workspace; else the no-project bucket."""
    uri = f"file://{cwd}"
    try:
        c = sqlite3.connect(f"file:{SUMMARY_DB}?mode=ro", uri=True)
        r = c.execute("select project_id from conversation_summaries where project_id != '' and workspace_uris like ? "
                      "order by last_modified_time desc limit 1", (f'%"{uri}"%',)).fetchone()
        c.close()
        if r:
            return r[0]
    except Exception:
        pass
    return "outside-of-project"


def _meta_blob(cwd, cid, now_ms, project):
    uri = f"file://{cwd}"
    ws = _b(1, uri.encode()) + _b(2, uri.encode()) + _b(3, b"")
    return (_b(1, ws) + _b(2, _ts(now_ms)) + _b(3, str(uuid.uuid4()).encode()) + _b(6, cid.encode())
            + _b(7, uri.encode()) + _b(18, project.encode()))


def _raw_summary(title, cwd, cid, traj_id, now_ms, meta):
    uri = f"file://{cwd}"
    ws = _b(1, uri.encode()) + _b(2, uri.encode()) + _b(3, b"")
    return (_b(1, title.encode()) + _v(2, 1) + _b(3, _ts(now_ms)) + _b(4, traj_id.encode()) + _v(5, 1)
            + _b(7, _ts(now_ms)) + _b(9, ws) + _b(10, _ts(now_ms)) + _b(15, _b(1, title.encode()))
            + _v(16, 0) + _b(17, meta) + _v(22, 4) + _v(28, 4))


INDEX_PB = os.path.join(BASE, "agyhub_summaries_proto.pb")
INDEX_APPEND = True


def _index_append(cid, raw):
    """Append one entry to the hub index (repeated field 1 = {1: id, 2: raw_summary}). Quit Antigravity first."""
    with open(INDEX_PB, "ab") as f:
        f.write(_b(1, _b(1, cid.encode()) + _b(2, raw)))


def _running():
    import subprocess
    r = subprocess.run(["pgrep", "-f", "Antigravity.app/Contents/MacOS/Antigravity"], capture_output=True)
    return r.returncode == 0


def _index_remove(cid):
    from ..adapters import antigravity as ag
    if not os.path.exists(INDEX_PB):
        return
    data = open(INDEX_PB, "rb").read()
    keep = b"".join(_b(1, v) for f, t, v in ag._parse(data) if t == "b" and cid.encode() not in v[:60])
    if len(keep) != len(data):
        open(INDEX_PB, "wb").write(keep)


def backup():
    from ._backup import prune  # retention applied after the new backup is created
    ensure_data_dir()
    os.makedirs(BACKUP_DIR, exist_ok=True)
    dst = os.path.join(BACKUP_DIR, f"antigravity-{int(time.time())}.db")
    src = sqlite3.connect(f"file:{SUMMARY_DB}?mode=ro", uri=True)
    out = sqlite3.connect(dst)
    with out:
        src.backup(out)
    out.close(); src.close()
    prune("antigravity")
    return dst


def _template_conv() -> str:
    """Newest existing conversation DB: its schema is copied so the new file matches what Antigravity wrote."""
    files = [os.path.join(CONV_DIR, f) for f in os.listdir(CONV_DIR) if f.endswith(".db")]
    if not files:
        raise RuntimeError("no existing Antigravity conversation to copy the schema from")
    return max(files, key=os.path.getmtime)


def _schema(path):
    c = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    rows = c.execute("select sql from sqlite_master where sql is not null and name not like 'sqlite_%' "
                     "and type in ('table','index') order by type desc").fetchall()
    c.close()
    return [r[0] for r in rows]


def _iso(ms):
    return datetime.datetime.fromtimestamp(ms / 1000, datetime.timezone.utc).isoformat(sep=" ")


def write(sess: Session, mode: str = "inject", cwd: str = None, make_backup: bool = True, title_prefix: str = ""):
    if mode != "inject":
        raise NotImplementedError("Antigravity native write is not supported; use inject")
    if _running():
        raise RuntimeError("请先退出 Antigravity 再转交:它运行时会覆盖会话索引,新会话可能不显示")
    cwd = cwd or sess.meta.cwd or os.getcwd()
    now = int(time.time() * 1000)
    cid = str(uuid.uuid4())
    hdr = f"以下是从 {sess.meta.source} 转交过来的历史会话(原工作目录 {sess.meta.cwd}),请在此基础上继续:\n\n"
    text = hdr + sess.to_transcript()
    title = (title_prefix + (sess.meta.title or "Imported session"))[:80]

    traj = str(uuid.uuid4())
    project = _project_for(cwd)
    meta = _meta_blob(cwd, cid, now, project)
    raw = _raw_summary(title, cwd, cid, traj, now, meta)
    tmpl = _template_conv()
    dst = os.path.join(CONV_DIR, cid + ".db")
    try:
        out = sqlite3.connect(dst)
        try:
            # Antigravity treats user_version=0 as "trajectory db is not initialized"; native files are WAL, 32 KiB pages.
            out.execute("pragma page_size=32768")
            out.execute("pragma journal_mode=wal")
            out.execute("pragma user_version=1")
            with out:
                for stmt in _schema(tmpl):
                    out.execute(stmt)
                out.execute("insert into steps (idx, step_type, status, step_payload, step_format) values (0, ?, 3, ?, 0)",
                            (USER_STEP, _step_payload(text, now, traj, cid)))
                out.execute("insert into trajectory_meta (trajectory_id, cascade_id, trajectory_type, source) values (?,?,4,1)",
                            (traj, cid))
                out.execute("insert into trajectory_metadata_blob (id, data) values ('main', ?)", (meta,))
        finally:
            out.close()

        ws = json.dumps([f"file://{cwd}"]) if cwd else "[]"
        sc = sqlite3.connect(SUMMARY_DB, timeout=10, isolation_level=None)
        try:
            sc.execute("BEGIN IMMEDIATE")
            sc.execute("insert into conversation_summaries (conversation_id, title, preview, step_count, last_modified_time, "
                       "workspace_uris, status, source, agent_name, last_user_input_time, last_user_input_step_index, "
                       "app_data_dir, project_id, raw_summary) values (?,?,?,1,?,?,'CASCADE_RUN_STATUS_IDLE','','antigravity',?,0,'antigravity',?,?)",
                       (cid, title, title, _iso(now), ws, _iso(now), project, raw))
            sc.execute("COMMIT")
        except Exception:
            if sc.in_transaction:
                sc.execute("ROLLBACK")
            raise
        finally:
            sc.close()
        if INDEX_APPEND:
            _index_append(cid, raw)
    except Exception:
        # Any failure after the conversation file was created: remove it so no orphan conversation is left behind.
        _discard(dst)
        try:  # the summary row may already be committed if the index append failed
            c = sqlite3.connect(SUMMARY_DB, timeout=10)
            with c:
                c.execute("delete from conversation_summaries where conversation_id=?", (cid,))
            c.close()
        except Exception:
            pass
        raise
    return {"id": cid, "path": dst}


def _discard(path: str):
    for suffix in ("", "-wal", "-shm", "-journal"):
        if os.path.exists(path + suffix):
            os.remove(path + suffix)


def delete(session_id: str):
    """Test cleanup only: removes the conversation this writer created."""
    sc = sqlite3.connect(SUMMARY_DB, timeout=10, isolation_level=None)
    try:
        sc.execute("BEGIN IMMEDIATE")
        sc.execute("delete from conversation_summaries where conversation_id=?", (session_id,))
        sc.execute("COMMIT")
    finally:
        sc.close()
    _index_remove(session_id)
    p = os.path.join(CONV_DIR, session_id + ".db")
    for suffix in ("", "-wal", "-shm"):
        if os.path.exists(p + suffix):
            os.remove(p + suffix)
