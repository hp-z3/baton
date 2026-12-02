"""CLI: python -m engine.cli list|show|archive|handoff ... (JSON output)."""
import argparse, json, sys
from dataclasses import asdict
from . import store
from .adapters import opencode, dsh, workbuddy, antigravity

ADAPTERS = {"opencode": opencode, "dsh": dsh, "workbuddy": workbuddy, "antigravity": antigravity}


def _writers():
    from .writers import opencode_writer, dsh_writer, workbuddy_writer
    return {"opencode": opencode_writer, "dsh": dsh_writer, "workbuddy": workbuddy_writer}


def cmd_list(a):
    am = store.archived_map()
    out = []
    for name, mod in ADAPTERS.items():
        if a.agent and name != a.agent:
            continue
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


def _slim(d, max_text=4000, max_reasoning=1500):
    """Trim a session dict to what the UI actually renders (the app shows at most this much per block).

    Tool arguments/outputs and per-block extras are dropped; the UI only reads tool name and status.
    """
    for m in d["messages"]:
        for b in m["blocks"]:
            if b["kind"] == "reasoning":
                b["text"] = b["text"][:max_reasoning]
            elif b["kind"] == "text":
                b["text"] = b["text"][:max_text]
            t = b.get("tool")
            if t:
                b["tool"] = {"name": t["name"], "status": t["status"]}
            b["extra"] = {}
    return d


def cmd_show(a):
    sess = ADAPTERS[a.agent].load(a.id)
    if a.full:
        print(sess.to_json())
    else:
        print(json.dumps(_slim(sess.to_dict()), ensure_ascii=False))


def cmd_archive(a):
    store.set_archived(a.agent, a.id, a.flag == "1")
    print(json.dumps({"ok": True}))


def cmd_handoff(a):
    sess = ADAPTERS[a.src].load(a.id)
    writers = _writers()
    mode, note, res = a.mode, "", None
    if a.dst not in writers:
        print(json.dumps({"ok": False, "error": (f"{a.dst} is a read-only source (export only); choose another target" if a.dst == "antigravity" else f"writer for {a.dst} not implemented")}))
        sys.exit(2)
    if mode == "native":
        try:
            res = writers[a.dst].write(sess, mode="native", cwd=a.cwd, title_prefix=f"[from {a.src}] ")
        except Exception as e:  # fall back to context injection
            mode, note = "inject", f"native failed: {e}"
    if res is None:
        res = writers[a.dst].write(sess, mode="inject", cwd=a.cwd, title_prefix=f"[from {a.src}] ")
    store.add_handoff(a.src, a.id, a.dst, res["id"], mode, note)
    print(json.dumps({"ok": True, "mode": mode, "note": note, **res}, ensure_ascii=False))


def main():
    p = argparse.ArgumentParser()
    sp = p.add_subparsers(dest="c", required=True)
    l = sp.add_parser("list"); l.add_argument("--agent"); l.add_argument("--limit", type=int, default=500); l.add_argument("--archived", choices=["0", "1"]); l.set_defaults(f=cmd_list)
    s = sp.add_parser("show"); s.add_argument("agent"); s.add_argument("id"); s.add_argument("--full", action="store_true"); s.set_defaults(f=cmd_show)
    r = sp.add_parser("archive"); r.add_argument("agent"); r.add_argument("id"); r.add_argument("flag", choices=["0", "1"]); r.set_defaults(f=cmd_archive)
    h = sp.add_parser("handoff"); h.add_argument("src"); h.add_argument("id"); h.add_argument("dst"); h.add_argument("--mode", choices=["native", "inject"], default="native"); h.add_argument("--cwd"); h.set_defaults(f=cmd_handoff)
    a = p.parse_args(); a.f(a)


if __name__ == "__main__":
    main()
