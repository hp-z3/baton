## Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

## [Unreleased]

## [0.1.1]

### Fixed
- Antigravity adapter: a session's user-turn count could be reported one higher than the real value. `_text()` rejected any non-printable Unicode character, including Private Use Area characters (category `Co`, e.g. icon-font glyphs pasted into a message), causing `load()` to drop that message while `list_sessions()`'s raw step count still included it. `_text()` now allows `Co` characters through while still rejecting other control characters.
- Synced `CLAUDE.md`'s Commands section with `README.md`/`engine/cli.py`: added the missing `plugins` and `about` subcommands.
