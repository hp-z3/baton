"""Agent plugin registry.

A plugin is a directory under engine/plugins/<id>/ with:
  plugin.json   manifest (see docs/plugin-plan.md for the fields)
  adapter.py    required: available(), list_sessions(limit), load(session_id)
  writer.py     required when "writable" is true: write(...), delete(...), optional backup()

Manifests are read eagerly (cheap, JSON only). Modules are imported on first use. Importing an adapter
only defines path constants; session data is read only for enabled plugins.

Enabled state lives in the store. A plugin the user has not chosen yet is enabled when its agent is
installed (adapter.available()), so the first run starts from the detected agents. A broken plugin is reported in errors()
and skipped; it does not stop the other plugins from loading.
"""
import importlib, json, os
from . import store

API = 1
PLUGIN_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "plugins")
REQUIRED = ("api", "id", "name", "color", "aliases", "writable", "native", "backup")

_found = None  # (manifests, errors), filled on first use


def _validate(dir_name, m):
    missing = [k for k in REQUIRED if k not in m]
    if missing:
        raise ValueError("manifest misses " + ", ".join(missing))
    if m["api"] != API:
        raise ValueError(f"api {m['api']} is not supported (engine speaks {API})")
    if m["id"] != dir_name:
        raise ValueError(f"id {m['id']!r} does not match directory {dir_name!r}")
    if m["backup"] not in ("db", "none"):
        raise ValueError("backup must be 'db' or 'none'")
    return m


def discover(root=PLUGIN_ROOT):
    """Return (manifests, errors). manifests maps id to manifest, sorted by "order" then id."""
    manifests, errors = {}, {}
    for d in sorted(os.listdir(root)):
        path = os.path.join(root, d)
        if d.startswith((".", "_")) or not os.path.isdir(path):
            continue
        try:
            with open(os.path.join(path, "plugin.json"), encoding="utf8") as f:
                m = _validate(d, json.load(f))
            if not os.path.isfile(os.path.join(path, "adapter.py")):
                raise ValueError("adapter.py is missing")
            if m["writable"] and not os.path.isfile(os.path.join(path, "writer.py")):
                raise ValueError("writable plugin has no writer.py")
            manifests[m["id"]] = m
        except Exception as e:  # one bad plugin must not hide the others
            errors[d] = str(e)
    ordered = sorted(manifests.values(), key=lambda m: (m.get("order", 100), m["id"]))
    return {m["id"]: m for m in ordered}, errors


def icon_data_uri(pid):
    """The plugin's icon as a data: URI, so the Web UI needs no per-agent image path."""
    import base64
    path = os.path.join(PLUGIN_ROOT, pid, "icon.png")
    if not os.path.isfile(path):
        return None
    with open(path, "rb") as f:
        return "data:image/png;base64," + base64.b64encode(f.read()).decode("ascii")


def _load():
    global _found
    if _found is None:
        _found = discover()
    return _found


def manifests():
    return _load()[0]


def errors():
    return _load()[1]


def adapter(pid):
    if pid not in manifests():
        raise KeyError(f"unknown agent {pid}")
    return importlib.import_module(f"engine.plugins.{pid}.adapter")


def writer(pid):
    m = manifests().get(pid)
    if not m or not m["writable"]:
        raise KeyError(f"writer for {pid} not implemented")
    return importlib.import_module(f"engine.plugins.{pid}.writer")


def settings():
    """{id: {"enabled": bool, "chosen": bool, "available": bool}} for every discovered plugin.
    chosen is False while the user has never set that plugin; its enabled value then comes from detection."""
    chosen = store.plugin_settings()
    out = {}
    for pid in manifests():
        available = adapter(pid).available()
        on = chosen[pid] if pid in chosen else available
        out[pid] = {"enabled": on, "chosen": pid in chosen, "available": available}
    return out


def first_run():
    return not store.plugin_settings()


def enabled_ids():
    return [pid for pid, s in settings().items() if s["enabled"]]
