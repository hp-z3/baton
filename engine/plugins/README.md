# Agent plugins

Each directory here is one agent. Baton finds them through `engine/registry.py`; nothing else lists agents.

```
engine/plugins/<id>/
  plugin.json   manifest, required
  adapter.py    required: available(), list_sessions(limit), load(session_id)
  writer.py     required when "writable" is true: write(...), delete(...), optional backup()
  icon.png      shown in the agent list and the chooser
  __init__.py   empty
```

## plugin.json

| field | required | meaning |
|---|---|---|
| `api` | yes | Interface version. Must equal the engine's `API` (currently `1`). |
| `id` | yes | Equal to the directory name. Stored in meta.db as the session `source`, so it must never change. |
| `name` | yes | Display name. |
| `color` | yes | Hex colour for the drop target and tiles. |
| `aliases` | yes | Command-palette search words, a list of strings. |
| `writable` | yes | Whether handoffs can write into this agent. Needs `writer.py`. |
| `native` | yes | Whether native (resumable) writes are possible. When false, handoffs use inject mode. |
| `backup` | yes | `"db"`: `writer.backup()` runs before each write. `"none"`: no backup step. |
| `no_backup_reason` | no | Text shown when `backup` is `"none"`. |
| `resume_command` | no | Shell command shown after a handoff; `{id}` is the new session id. |
| `open_hint` | no | Text shown after a handoff instead of the generic "open it in the list" line; `{src}` is the source agent id. |
| `quit_required` | no | `true` when the app must be closed before writing (the UI shows a warning). |
| `order` | no | Tile and shortcut order. Default 100, ties sort by id. |

A plugin that fails validation is listed under `errors` by `python3 -m engine.cli plugins` and skipped. The other plugins still load.

## Enabled state

`plugins set <id> 0|1` stores the choice in meta.db. A plugin the user has not chosen follows detection: it is enabled when `adapter.available()` is true. Disabled plugins are never imported, `list` skips them, and `show` and `handoff` refuse them.

## Adapter contract

- `available()` checks that the agent's store exists. It must not read session data.
- `list_sessions(limit)` returns `SessionMeta` items from `engine/uir.py`.
- `load(session_id)` returns a `Session`.
- Read only. Never write to the agent's store from an adapter.

## Writer contract

- `write(sess, mode, cwd, make_backup, title_prefix)` creates one new session and returns `{"id": ..., "backup": ..., "mode": ...}`. It must never modify the source session.
- `delete(session_id)` removes a session it created. Used only by tests and probes.
- `backup()` takes a backup of the target store and returns its path. Use `engine/backup.py` `prune()` for retention.
- Write in one transaction after the backup, the same way the opencode writer does.

## Adding a plugin

1. Copy an existing directory (for example `dsh/`) and change `id`.
2. Implement `adapter.py`, then `writer.py` if the agent can take handoffs.
3. Add `icon.png`.
4. Run `python3 -m engine.cli plugins` and check that the new entry has no error.
5. Add the id to `engine/tests/test_handoff.py` if round-trip tests should cover it.
