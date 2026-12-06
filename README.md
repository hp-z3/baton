# Baton

*Formerly Agent Sync.*

Baton is a macOS tool that aggregates local session history from four AI coding agents — **OpenCode**, **DeepSeek Harness**, **WorkBuddy**, and **Antigravity** — and hands a session off from one agent to another by writing it into the target agent's native store. The target can then resume the session as if it had created it itself.

![Home view with a drag-to-handoff dock](docs/images/home-drag-handoff.png)

| Focus reader | Handoff in progress |
| --- | --- |
| ![Focus reader](docs/images/focus-reader.png) | ![Relay progress](docs/images/relay-progress.png) |

![Command palette (⌘K)](docs/images/command-palette.png)

## Features

- **Pick your agents.** On first launch Baton asks which agents to read; detected ones start checked. Change the choice any time in Settings (`⌘,`, the toolbar button, or the command palette). Unchecking an agent only stops reading it. Nothing is deleted, and the handoff log and archive marks are kept.
- **About page** with the version, enabled agents, handoff count, data and backup folders (with sizes), the engine's Python version and the project link.
- **Click to open.** A single click opens a session. The arrow keys move the selection and `↵` opens it.
- **Drag to hand off.** Drag a card onto an agent in the dock, or press `⌘T` in the reader.

## Why

Each agent keeps its sessions in its own private storage, so switching agents means losing the old context. Copy-pasting text loses tool calls, reasoning and file changes. Baton reads every local session into a unified format, then writes it into the target agent's native format so the handoff keeps as much detail as possible.

## How it works

- `engine/` — stdlib-only Python package. `engine/uir.py` defines the Unified Intermediate Representation (UIR). Each agent is a plugin under `engine/plugins/<id>/` (manifest, read adapter, optional native writer, icon); the contract is in [engine/plugins/README.md](engine/plugins/README.md). The UI names no agent: it reads the list from the engine. Antigravity has no native writer because its session payloads are schema-less protobuf. Handoffs into it always use inject mode, which creates a new conversation with the transcript. **Quit Antigravity before handing off into it**: it maintains a session index that would overwrite the new entry, so Baton refuses to write while it is running. Start it again afterwards to see the new session.
- `app/` — native macOS shell built with SwiftPM (macOS 13+, no Xcode project). The interface is plain HTML/CSS/JS in `app/Web/`, rendered in a `WKWebView`; Swift provides the window and calls the Python CLI through a subprocess, talking JSON.

**DeepSeek Harness:** DSH lists a session only if a workspace in `~/.dsh/storages/workspace.json` names it, so Baton registers each handoff there (and backs the file up first). DSH reads that file when it starts, so **restart DSH after a handoff** to see the new session.

Archiving is stored in Baton's own SQLite metadata DB and never modifies the source agent's data. Handoff first tries a native write; if that fails it falls back to creating a new session with the old conversation injected as context. Before writing, Baton takes an online backup of the target database and keeps only the two most recent backups per agent.

## Commands

Run from the repo root:

```bash
python3 -m engine.cli list [--agent opencode|dsh|workbuddy|antigravity] [--limit N] [--archived 0|1]
python3 -m engine.cli show <agent> <session_id>
python3 -m engine.cli archive <agent> <session_id> 0|1
python3 -m engine.cli handoff <src> <session_id> <dst> [--mode native|inject] [--cwd PATH]
python3 -m engine.cli plugins [set <id> 0|1]   # list agent plugins / enable or disable one
python3 -m engine.cli about                    # version and paths shown on the About page
```

Build the app:

```bash
./build_app.sh        # builds build/Baton.app
cd app && swift build # development build of the Swift shell only
python3 tools/dev_server.py   # run the UI in a browser at http://127.0.0.1:8765 against your real sessions
```

Tests that only read, or that use temporary files, are safe to run any time:

```bash
python3 -m unittest engine.tests.test_plugins engine.tests.test_dsh_workspace engine.tests.test_readers
```

`test_handoff` writes real sessions into the local agents' stores and cleans up afterwards; run it only if all agents are installed with history:

```bash
python3 -m unittest engine.tests.test_handoff
```

## Requirements

- macOS 13+
- Python 3.11+
- `zstd` on PATH (used by the DSH adapter)
- Swift 6 / SwiftPM for building the app (Command Line Tools are enough; Xcode is not required)

## License

MIT — see [LICENSE](LICENSE).
