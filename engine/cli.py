"""CLI: python -m engine.cli list|show|archive|history|handoff ... (JSON output on stdout).

`handoff --events` additionally writes progress events to stderr, one per line, prefixed with
"@@EVENT " so callers can tell them apart from Python warnings or tracebacks.
"""
import argparse, json, os, sys, time
from dataclasses import asdict
import platform
from . import store, registry, version, paths


def cmd_list(a):
    am = store.archived_map()
    out = []
    for name in registry.enabled_ids():
        if a.agent and name != a.agent:
            continue
        mod = registry.adapter(name)
        if not mod.available():
            continue
        for m in mod.list_sessions(a.limit):
            d = asdict(m)
            d["archived"] = am.get((name, m.session_id), False)  # unified archive: our DB only
            out.append(d)
    if a.archived is not None:
        out = [x for x in out if x["archived"] == (a.archived == "1")]
    out.sort(key=lambda x: x.get("updated_ms") or 0, reverse=True)
    print(json.dumps(out, ensure_ascii=False))


# ---------- show ----------

_ARG_KEYS = ("command", "cmd", "CommandLine", "commandLine", "filePath", "file_path", "path", "AbsolutePath",
             "TargetFile", "pattern", "query", "Query", "url", "Url", "description")


def _clip(s, n=200):
    s = " ".join(str(s).split())
    return s if len(s) <= n else s[:n].rstrip() + "…"


def _arg_summary(args):
    """One readable line for a tool call: the command / path / query it was about."""
    if not isinstance(args, dict):
        return _clip(args) if args else ""
    for k in _ARG_KEYS:
        v = args.get(k)
        if isinstance(v, str) and v.strip():
            return _clip(v)
    for v in args.values():
        if isinstance(v, str) and v.strip():
            return _clip(v)
    return _clip(json.dumps(args, ensure_ascii=False)) if args else ""


def _slim(d, max_text=4000, max_reasoning=1500, max_output=1500):
    """Trim a session dict to what the UI renders: long text is cut, tool calls keep a one-line argument
    summary, duration and an output preview, and file attachments keep only their name/mime."""
    for m in d["messages"]:
        for b in m["blocks"]:
            if b["kind"] == "reasoning":
                b["text"] = b["text"][:max_reasoning]
            elif b["kind"] == "text":
                b["text"] = b["text"][:max_text]
            t = b.get("tool")
            if t:
                s, e = t.get("start_ms"), t.get("end_ms")
                dur = e - s if isinstance(s, int) and isinstance(e, int) and 0 <= e - s < 86_400_000 else None
                b["tool"] = {"name": t["name"], "status": t["status"], "args": _arg_summary(t.get("arguments")),
                             "duration_ms": dur, "output": (t.get("output") or "")[:max_output]}
            ex = b.get("extra") or {}
            b["extra"] = {k: ex[k] for k in ("filename", "mime") if ex.get(k)} if b["kind"] == "file" else {}
    return d


def _require_enabled(pid):
    if pid not in registry.enabled_ids():
        _fail(f"agent {pid} is not enabled", 2)


def cmd_show(a):
    _require_enabled(a.agent)
    sess = registry.adapter(a.agent).load(a.id)
    if a.full:
        print(sess.to_json())
    else:
        print(json.dumps(_slim(sess.to_dict()), ensure_ascii=False))


def cmd_archive(a):
    store.set_archived(a.agent, a.id, a.flag == "1")
    print(json.dumps({"ok": True}))


def cmd_history(a):
    print(json.dumps(store.handoffs(), ensure_ascii=False))


def cmd_plugins(a):
    """`plugins` lists plugins and their state. `plugins set <id> 0|1` enables or disables one plugin.
    Changing this setting never touches any agent's data."""
    if a.action == "set":
        if a.id not in registry.manifests():
            _fail(f"unknown plugin {a.id}", 2)
        try:
            store.set_plugin(a.id, a.flag == "1")
        except Exception as e:  # e.g. the meta.db is not writable; report it as a normal JSON error
            _fail(f"cannot save plugin setting: {e}")
        print(json.dumps({"ok": True}))
        return
    st = registry.settings()
    rows = []
    for pid, m in registry.manifests().items():
        rows.append({**m, **st[pid], "icon": registry.icon_data_uri(pid)})
    print(json.dumps({"first_run": registry.first_run(), "plugins": rows, "errors": registry.errors()}, ensure_ascii=False))


def _dir_size(path):
    total = n = 0
    for root, _, files in os.walk(path):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f)); n += 1
            except OSError:
                pass
    return total, n


def cmd_about(a):
    """Facts for the About page. Read-only: it never writes a setting."""
    plugins = []
    state = registry.settings()
    for pid, m in registry.manifests().items():
        st = state[pid]
        plugins.append({"id": pid, "name": m["name"], "enabled": st["enabled"], "available": st["available"]})
    db = store.DB
    handoffs = 0
    if os.path.exists(db):
        try:
            handoffs = len(store.handoffs())
        except Exception:
            pass
    size, files = _dir_size(paths.BACKUP_DIR) if os.path.isdir(paths.BACKUP_DIR) else (0, 0)
    print(json.dumps({
        "name": "Baton", "version": version.VERSION, "repo": version.REPO_URL,
        "python": platform.python_version(), "engine_root": os.path.dirname(os.path.abspath(__file__)),
        "data_dir": paths.DATA_DIR, "db": db, "backup_dir": paths.BACKUP_DIR,
        "backup_bytes": size, "backup_files": files, "handoffs": handoffs,
        "plugins": plugins, "plugin_errors": registry.errors(),
    }, ensure_ascii=False))


# ---------- handoff ----------

def _stats(sess):
    blocks = [b for m in sess.messages for b in m.blocks]
    tools = [b.tool for b in blocks if b.kind == "tool" and b.tool]
    return {"users": sum(1 for m in sess.messages if m.role == "user"), "messages": len(sess.messages),
            "tools": len(tools), "tool_outputs": sum(1 for t in tools if t.output),
            "reasoning": sum(1 for b in blocks if b.kind == "reasoning"), "files": sum(1 for b in blocks if b.kind == "file")}


class _Events:
    def __init__(self, on):
        self.on = on
        self.t0 = {}

    def __call__(self, step, status, **detail):
        if status == "running":
            self.t0[step] = time.time()
        elif step in self.t0:
            detail["ms"] = int((time.time() - self.t0.pop(step)) * 1000)
        if self.on:
            sys.stderr.write("@@EVENT " + json.dumps({"step": step, "status": status, **detail}, ensure_ascii=False) + "\n")
            sys.stderr.flush()


def _fail(msg, code=1):
    print(json.dumps({"ok": False, "error": msg}, ensure_ascii=False))
    sys.exit(code)


def cmd_handoff(a):
    m = registry.manifests().get(a.dst)
    if not m or not m["writable"]:
        _fail(f"writer for {a.dst} not implemented", 2)
    if a.dst == a.src:
        _fail("source and target are the same agent", 2)
    _require_enabled(a.src)
    _require_enabled(a.dst)
    ev = _Events(a.events)
    w = registry.writer(a.dst)

    ev("read", "running")
    try:
        sess = registry.adapter(a.src).load(a.id)
    except Exception as e:
        ev("read", "error", message=str(e))
        _fail(f"cannot read {a.src} session: {e}")
    src_stats = _stats(sess)
    ev("read", "done", **src_stats)

    # Back up the target store up front (writers' own backup is then skipped) so progress is reportable.
    backup = None
    if m["backup"] == "db":
        ev("backup", "running")
        try:
            backup = w.backup()
        except Exception as e:
            ev("backup", "error", message=str(e))
            _fail(f"backup failed, nothing was written: {e}")
        ev("backup", "done", path=backup, bytes=os.path.getsize(backup) if backup and os.path.exists(backup) else None)
    else:
        ev("backup", "skipped", reason=m.get("no_backup_reason", "该 agent 不需要备份"))

    mode, note, res = a.mode, "", None
    prefix = f"[from {a.src}] "
    if mode == "native" and not m["native"]:
        mode = "inject"
    if mode == "native":
        ev("write", "running", mode="native")
        try:
            res = w.write(sess, mode="native", cwd=a.cwd, make_backup=False, title_prefix=prefix)
            ev("write", "done", mode="native", id=res["id"])
        except Exception as e:  # fall back to context injection
            mode, note = "inject", f"native failed: {e}"
            ev("write", "error", mode="native", message=str(e))
    if res is None:
        ev("write", "running", mode="inject")
        try:
            res = w.write(sess, mode="inject", cwd=a.cwd, make_backup=False, title_prefix=prefix)
            ev("write", "done", mode="inject", id=res["id"])
        except Exception as e:
            ev("write", "error", mode="inject", message=str(e))
            _fail(f"write failed ({note + '; ' if note else ''}inject failed: {e})")
    res["backup"] = backup
    store.add_handoff(a.src, a.id, a.dst, res["id"], mode, note)

    # Read the new session back through the target's own adapter and compare what survived.
    ev("verify", "running")
    try:
        dst_stats = _stats(registry.adapter(a.dst).load(res["id"]))
        if mode == "native":
            ok = dst_stats["users"] == src_stats["users"] and dst_stats["tools"] == src_stats["tools"]
        else:
            ok = dst_stats["users"] == 1
        verify = {"ok": ok, "src": src_stats, "dst": dst_stats}
        ev("verify", "done" if ok else "warn", **verify)
    except Exception as e:
        verify = {"ok": False, "error": str(e)}
        ev("verify", "warn", message=str(e))
    print(json.dumps({"ok": True, "mode": mode, "note": note, **res, "verify": verify}, ensure_ascii=False))


def main():
    p = argparse.ArgumentParser()
    sp = p.add_subparsers(dest="c", required=True)
    l = sp.add_parser("list"); l.add_argument("--agent"); l.add_argument("--limit", type=int, default=500); l.add_argument("--archived", choices=["0", "1"]); l.set_defaults(f=cmd_list)
    s = sp.add_parser("show"); s.add_argument("agent"); s.add_argument("id"); s.add_argument("--full", action="store_true"); s.set_defaults(f=cmd_show)
    r = sp.add_parser("archive"); r.add_argument("agent"); r.add_argument("id"); r.add_argument("flag", choices=["0", "1"]); r.set_defaults(f=cmd_archive)
    sp.add_parser("history").set_defaults(f=cmd_history)
    sp.add_parser("about").set_defaults(f=cmd_about)
    pl = sp.add_parser("plugins"); pl.add_argument("action", nargs="?", choices=["set"]); pl.add_argument("id", nargs="?"); pl.add_argument("flag", nargs="?", choices=["0", "1"]); pl.set_defaults(f=cmd_plugins)
    h = sp.add_parser("handoff"); h.add_argument("src"); h.add_argument("id"); h.add_argument("dst")
    h.add_argument("--mode", choices=["native", "inject"], default="native"); h.add_argument("--cwd")
    h.add_argument("--events", action="store_true", help="write progress events to stderr as '@@EVENT <json>' lines")
    h.set_defaults(f=cmd_handoff)
    a = p.parse_args(); a.f(a)


if __name__ == "__main__":
    main()
