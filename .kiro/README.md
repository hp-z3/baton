# Kiro project notes

Agent Sync aggregates local AI coding agent sessions and hands them off between
agents in their native formats.

- `engine/` — Python CLI engine and agent adapters/writers.
- `app/` — SwiftUI macOS app (SwiftPM, no Xcode project).

Build the app with `./build_app.sh`. Run engine tests with
`python3 -m unittest engine.tests.test_handoff`.
