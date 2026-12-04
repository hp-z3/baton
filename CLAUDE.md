# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

Baton (formerly "Agent Sync"; the repo and directory are named `baton`): a macOS tool that aggregates local session history from four AI coding agents (opencode, DSH, WorkBuddy, Antigravity) and "hands off" a session from one agent to another by writing it into the target agent's native store. It has two parts:

- `engine/`: a Python package that does all the real work. It is stdlib-only and every CLI command prints JSON.
- `app/`: a native macOS shell (SwiftPM, macOS 13+, no Xcode project). The UI itself is plain HTML/CSS/JS in `app/Web/`, rendered by a `WKWebView`; Swift only provides the window, the engine bridge and a few system actions. The UI strings are Chinese.

The product spec is `tmp/design/agent_sync_macos_prd.md` (Chinese). Where the PRD and the code disagree, trust the code. For example, the PRD says backups are `*.bak-{timestamp}`, but the code writes to `backups/` with retention. `tmp/` is scratch space (design notes, one-off patch scripts), not product code.

## Commands

Run engine commands from the repo root, since the package is imported as `engine`:

```bash
python3 -m engine.cli list [--agent opencode|dsh|workbuddy|antigravity] [--limit N] [--archived 0|1]
python3 -m engine.cli show <agent> <session_id>
python3 -m engine.cli archive <agent> <session_id> 0|1
python3 -m engine.cli handoff <src> <session_id> <dst> [--mode native|inject] [--cwd PATH]
python3 -m engine.cli plugins [set <id> 0|1]   # list agent plugins / enable or disable one
python3 -m engine.cli about                    # version and paths shown on the About page

python3 -m unittest engine.tests.test_handoff                           # all tests
python3 -m unittest engine.tests.test_handoff.Handoff.test_inject_fallback   # single test

./build_app.sh        # builds build/Baton.app (swift build -c release, manual bundle, ad-hoc codesign)
cd app && swift build # dev build of the Swift shell only
python3 tools/make_icon.py     # regenerates app/Resources/AppIcon.icns, icon_1024.png and app/Web/img/app.png from SVG (needs Google Chrome + playwright); 16/32px use a simplified drawing
python3 tools/dev_server.py   # serves app/Web in any browser at http://127.0.0.1:8765 with the real engine behind it (no Swift needed)
BATON_SNAPSHOT=/tmp/x build/Baton.app/Contents/MacOS/Baton  # headless self-check: loads the UI in the real WKWebView, saves native-home.png, exits (add BATON_PROBE=1 to also run a REAL handoff through the native bridge: it creates a session you must delete)
```

The app finds the engine through `BATON_ROOT` (the directory containing `engine/`), falling back to the bundle's `Resources/` and then the current directory. It finds Python through `BATON_PYTHON`, then a hardcoded list of common paths.

## Architecture

**UIR is the hub.** `engine/uir.py` defines the Unified Intermediate Representation: `Session` (meta + `Message`s) → `Block`s of kind `text | reasoning | tool | file`, with `ToolCall` holding args, output and status. Every adapter converts its agent's format into UIR. Every writer converts UIR back to the target agent's native format. N agents therefore need N readers and N writers, not N² converters.

- Each agent is a plugin under `engine/plugins/<id>/`: `plugin.json` (name, colour, aliases, `writable`, `native`, `backup`, UI text flags), `adapter.py` (read-only; exposes `available()`, `list_sessions(limit)` and `load(session_id)`), optional `writer.py`, and `icon.png`. `engine/registry.py` discovers the manifests and imports a plugin's modules only when it is enabled. See `engine/plugins/README.md`. Each adapter reads a different store:
  - opencode: SQLite at `~/.local/share/opencode/opencode.db`. It prefers the v2 schema (`session_v2` + `session_message`) and falls back to the legacy v1 tables.
  - DSH: zstd-compressed JSONL under `~/.dsh/sessions/`. It shells out to the `zstd` binary, so `zstd` must be on PATH. Its native archive list lives in `~/.dsh/storages/workspace.json`.
  - WorkBuddy: JSONL under `~/.workbuddy/projects/`, plus `~/.workbuddy/workbuddy.db` for titles and archive/deleted state.
  - Antigravity: SQLite files whose step payloads are schema-less protobuf. It uses a hand-written minimal decoder (`_parse`/`_get`), so field numbers are hardcoded and fragile.
- Writers exist for opencode, dsh, workbuddy and antigravity. Antigravity's manifest sets `"native": false`, so the CLI always uses inject mode for it, because its step payloads are undocumented protobuf. Each writer exposes `write(sess, mode, cwd, make_backup, title_prefix)` and `delete(session_id)`. `delete` exists for test cleanup (and for removing sessions a self-check/probe created); the app UI never calls it.
  - Antigravity writer details: a new conversation only shows up and loads if the `.db` has `user_version=1` (WAL, 32 KiB pages; otherwise the language server logs "trajectory db is not initialized" and the UI spins), `trajectory_metadata_blob`, a user step shaped like a native one, a `raw_summary` protobuf plus `project_id` in `conversation_summaries.db`, and an entry appended to `~/.gemini/antigravity/agyhub_summaries_proto.pb`. The index is maintained by the running app, so the writer refuses to write while Antigravity is running. Quit it first.
- `engine/cli.py` is the only entry point the app uses (`list`, `show`, `archive`, `history`, `handoff`). `list` rows carry an `excerpt` (first user message) for card previews; `show` keeps one-line tool argument summaries, durations and output previews; `handoff --events` prints `@@EVENT {json}` progress lines on stderr (read, backup, write, verify) and ends with a read-back verification that compares user turns and tool counts. `handoff` tries `native` mode first, unless the plugin manifest sets `"native": false`. If the writer raises, it falls back to `inject` mode and records the reason in `note`. Inject mode writes a single user message containing `Session.to_transcript()`. Unknown or read-only targets exit with code 2 and a JSON error on stdout.
- `engine/store.py` is the tool's own SQLite DB at `~/Library/Application Support/Baton/meta.db` (paths live in `engine/paths.py`; builds from before the rename used `MultiAgentSync/`, and `ensure_data_dir()` renames that directory to `Baton/` the first time it is needed). It holds the unified archive flags and the handoff log. **Archiving never touches the source agent's store**, though adapters still report each agent's `native_archived` state.
- `engine/backup.py` has the shared backup retention helper (`prune`, keeps the newest 2 per agent). opencode's `backup()` takes an online SQLite backup before every write and then prunes. Check that dsh and workbuddy writers use the same helper when you change backup behavior.

**App side** (`app/`):

- `Web/` is the whole UI (design "v3 paper": warm light theme, serif headings, coral accent). `index.html` + `style.css` + `app.js` (state, rendering, keyboard, drag-to-dock, ⌘K palette, handoff overlay), `md.js` (small HTML-escaping Markdown renderer) and `bridge.js`. No build step, no dependencies. `app.js` talks to the engine only through `window.BATON_BRIDGE`.
- `bridge.js` has two backends with the same API: inside the app it uses `webkit.messageHandlers.engine` (reply-capable handler); in a normal browser it uses the HTTP API of `tools/dev_server.py`. That is what makes the UI testable with Playwright against real data.
- `Sources/Baton/main.swift` is the AppKit entry point and menu bar. `MainWindow.swift` owns the borderless-titlebar window, the `WKWebView`, the JS message handler (`engine`, `handoff`, `copy`, `reveal`, `dragRegions`, `ready`) and window dragging driven by the regions the page reports. `WebAssets.swift` serves `Contents/Resources/Web` under `baton://app/…` (path-traversal checked). `EngineRunner.swift` runs `python3 -m engine.cli …` with a command whitelist (`list/show/archive/history/handoff/plugins`), parses `@@EVENT ` progress lines on stderr, and widens PATH so a Finder-launched app can find Homebrew `zstd`. Read-only commands are killed after 90 s (handoff never is); `bridge.js` also rejects reads after 45–60 s so the UI shows an error instead of spinning. `BATON_TRACE=1` logs each engine call's duration to stderr.
- The page's CSP only allows its own origin. Navigation away from `baton://app` is cancelled, and message handlers reject any frame that is not the main frame of that origin.
- Engine JSON is consumed directly as JS objects. Changing the engine's JSON shape means updating `app/Web/app.js` (there are no Swift model types any more). `app.js` names no agent: it gets the agent list, names, colours, icons and behaviour flags from the `plugins` command.
- `build_app.sh` copies `engine/` and `app/Web/` into `Baton.app/Contents/Resources/` (excluding `tests`, `__pycache__`). The bundled app therefore runs the engine and UI copies from the bundle, not the repo. Rebuild after any change you want the app to pick up.

## Gotchas

- **Tests write to the user's real agent stores.** `test_handoff.py` picks real sessions from the live opencode, DSH and WorkBuddy data, writes copies into every other agent, round-trips them through the readers, and then calls `delete()`. They skip backups (`make_backup=False`). They need all three agents installed with some history, and they fail if the writers' `delete()` is broken. Don't run them casually, and never weaken the `finally: delete` cleanup.
- Writers mutate other applications' databases. The opencode writer uses a single `BEGIN IMMEDIATE` transaction on a WAL database and generates opencode-style IDs in its own `_Ids` class (`ses_` IDs are bitwise-inverted so new sessions sort first). Follow the same safety pattern (backup, then one transaction) for any new writer.
- A handoff must only create a new session in the target, titled with the `[from <src>] ` prefix. It must never modify the source session.
- Adding an agent means creating `engine/plugins/<id>/` with `plugin.json`, `adapter.py`, an optional `writer.py` and `icon.png`, following `engine/plugins/README.md`. No code in `cli.py` or `app.js` changes. Add the id to the test dicts in `test_handoff.py` if it should be round-trip tested. The `plugin.json` `id` must equal the directory name, and it is stored in meta.db, so never rename one.
