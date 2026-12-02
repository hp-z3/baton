# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

Agent Sync: a macOS tool that aggregates local session history from four AI coding agents (opencode, DSH, WorkBuddy, Antigravity) and "hands off" a session from one agent to another by writing it into the target agent's native store. It has two parts:

- `engine/`: a Python package that does all the real work. It is stdlib-only and every CLI command prints JSON.
- `app/`: a SwiftUI shell (SwiftPM, macOS 13+, no Xcode project). It only shells out to the engine. The UI strings are Chinese.

The product spec is `tmp/design/agent_sync_macos_prd.md` (Chinese). Where the PRD and the code disagree, trust the code. For example, the PRD says backups are `*.bak-{timestamp}`, but the code writes to `backups/` with retention. `tmp/` is scratch space (design notes, one-off patch scripts), not product code.

The repo has no commits yet and no README. Everything is untracked on `master`.

## Commands

Run engine commands from the repo root, since the package is imported as `engine`:

```bash
python3 -m engine.cli list [--agent opencode|dsh|workbuddy|antigravity] [--limit N] [--archived 0|1]
python3 -m engine.cli show <agent> <session_id>
python3 -m engine.cli archive <agent> <session_id> 0|1
python3 -m engine.cli handoff <src> <session_id> <dst> [--mode native|inject] [--cwd PATH]

python3 -m unittest engine.tests.test_handoff                           # all tests
python3 -m unittest engine.tests.test_handoff.Handoff.test_inject_fallback   # single test

./build_app.sh        # builds build/AgentSync.app (swift build -c release, manual bundle, ad-hoc codesign)
cd app && swift build # dev build of the Swift app only
```

The app finds the engine through `AGENTSYNC_ROOT` (the directory containing `engine/`), falling back to the bundle's `Resources/` and then the current directory. It finds Python through `AGENTSYNC_PYTHON`, then a hardcoded list of common paths.

## Architecture

**UIR is the hub.** `engine/uir.py` defines the Unified Intermediate Representation: `Session` (meta + `Message`s) → `Block`s of kind `text | reasoning | tool | file`, with `ToolCall` holding args, output and status. Every adapter converts its agent's format into UIR. Every writer converts UIR back to the target agent's native format. N agents therefore need N readers and N writers, not N² converters.

- `engine/adapters/<agent>.py` is read-only. Each exposes `available()`, `list_sessions(limit)` and `load(session_id)`. Each reads a different store:
  - opencode: SQLite at `~/.local/share/opencode/opencode.db`. It prefers the v2 schema (`session_v2` + `session_message`) and falls back to the legacy v1 tables.
  - DSH: zstd-compressed JSONL under `~/.dsh/sessions/`. It shells out to the `zstd` binary, so `zstd` must be on PATH. Its native archive list lives in `~/.dsh/storages/workspace.json`.
  - WorkBuddy: JSONL under `~/.workbuddy/projects/`, plus `~/.workbuddy/workbuddy.db` for titles and archive/deleted state.
  - Antigravity: SQLite files whose step payloads are schema-less protobuf. It uses a hand-written minimal decoder (`_parse`/`_get`), so field numbers are hardcoded and fragile.
- `engine/writers/<agent>_writer.py` exist only for opencode, dsh and workbuddy. Antigravity is intentionally export-only, and the CLI rejects it as a handoff target. Each writer exposes `write(sess, mode, cwd, make_backup, title_prefix)` and `delete(session_id)`. `delete` exists for test cleanup and is also called by the Swift `Bridge.cleanup`.
- `engine/cli.py` is the only entry point the app uses. `handoff` tries `native` mode first. If the writer raises, it falls back to `inject` mode and records the reason in `note`. Inject mode writes a single user message containing `Session.to_transcript()`. Unknown or read-only targets exit with code 2 and a JSON error on stdout.
- `engine/store.py` is the tool's own SQLite DB at `~/Library/Application Support/MultiAgentSync/meta.db`. It holds the unified archive flags and the handoff log. **Archiving never touches the source agent's store**, though adapters still report each agent's `native_archived` state.
- `engine/writers/_backup.py` has the shared backup retention helper (`prune`, keeps the newest 2 per agent). opencode's `backup()` takes an online SQLite backup before every write and then prunes. Check that dsh and workbuddy writers use the same helper when you change backup behavior.

**Swift side** (`app/Sources/AgentSync/`):

- `Bridge.swift` runs `python3 -m engine.cli …` as a subprocess with `PYTHONPATH` set to the engine root. It decodes the JSON stdout. `handoff` reports failures as JSON on stdout with a non-zero exit, so the bridge decodes stdout before treating a non-zero exit as an error.
- `AppModel.swift` is the single `@MainActor` view model: library/agent/path filters, sort, selection, and the handoff state machine (`HandoffState.form → executing → done/failed`).
- `Models.swift` holds the Codable mirrors of the engine's JSON, so changing the engine's JSON shape means updating these types.
- The UI follows the stitch design system (`stitch_agent_sync_macos_design_system (1)/DESIGN.md`): `Theme.swift` has the design tokens (agent palettes, adaptive light/dark hexes), `Components.swift` the shared badges, and the 3-column layout is split into `SidebarView.swift` (library views + multi-select agent filter + frequent dirs), `SessionListView.swift`, `DetailView.swift` (message quick-nav, one-click handoff bar), `MessageViews.swift` (bubbles, collapsible reasoning/tool panels, dark code blocks) and `HandoffSheet.swift` (target cards, mode radio cards, result states). `ContentView.swift` is only the root split view, toolbar, sheet and toast.
- `build_app.sh` copies `engine/` into `AgentSync.app/Contents/Resources/` (excluding `tests` and `__pycache__`). The bundled app therefore runs the engine copy from the bundle, not the repo. Rebuild after any engine change you want the app to pick up. The script does `cd "$ROOT/App"` while the directory on disk is `app`. That only works because macOS is case-insensitive by default.

## Gotchas

- **Tests write to the user's real agent stores.** `test_handoff.py` picks real sessions from the live opencode, DSH and WorkBuddy data, writes copies into every other agent, round-trips them through the readers, and then calls `delete()`. They skip backups (`make_backup=False`). They need all three agents installed with some history, and they fail if the writers' `delete()` is broken. Don't run them casually, and never weaken the `finally: delete` cleanup.
- Writers mutate other applications' databases. The opencode writer uses a single `BEGIN IMMEDIATE` transaction on a WAL database and generates opencode-style IDs in its own `_Ids` class (`ses_` IDs are bitwise-inverted so new sessions sort first). Follow the same safety pattern (backup, then one transaction) for any new writer.
- A handoff must only create a new session in the target, titled with the `[from <src>] ` prefix. It must never modify the source session.
- Adding an agent means adding an adapter, an optional writer and an entry in the `ADAPTERS` dict (and `_writers()`) in `cli.py`. It also means updating the Swift side: `allAgents`/`writableAgents` in `Models.swift`, `agentPalette` in `Theme.swift`, and the test dicts in `test_handoff.py`.
