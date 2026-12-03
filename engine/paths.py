"""Baton's own data locations.

Builds from before the rename (Agent Sync) kept everything in ~/Library/Application Support/MultiAgentSync.
ensure_data_dir() moves that directory to the new location once, the first time an engine command needs it.
It is a rename on the same volume, so nothing is copied and nothing can be half-moved."""
import os

_SUPPORT = os.path.expanduser("~/Library/Application Support")
DATA_DIR = os.path.join(_SUPPORT, "Baton")
LEGACY_DATA_DIR = os.path.join(_SUPPORT, "MultiAgentSync")
BACKUP_DIR = os.path.join(DATA_DIR, "backups")

_ready = False


def ensure_data_dir():
    global _ready
    if not _ready:
        if os.path.isdir(LEGACY_DATA_DIR) and not os.path.exists(DATA_DIR):
            try:
                os.rename(LEGACY_DATA_DIR, DATA_DIR)
            except OSError:
                pass  # several engine processes start together; another one migrated it first
        os.makedirs(DATA_DIR, exist_ok=True)
        _ready = True
    return DATA_DIR
