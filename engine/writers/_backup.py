"""Backup retention: keep only the newest N backups per agent so repeated handoffs cannot fill the disk."""
import glob, os
from ..paths import BACKUP_DIR
KEEP = 2


def prune(prefix, keep=KEEP):
    files = sorted(glob.glob(os.path.join(BACKUP_DIR, prefix + "-*.db")), key=os.path.getmtime, reverse=True)
    removed = []
    for f in files[keep:]:
        os.remove(f)
        removed.append(f)
    return removed
