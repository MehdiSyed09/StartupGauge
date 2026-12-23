"""Daily copy of the database, so one damaged file does not lose every account and chat.

At start-up, if the newest copy is older than 20 hours, SQLite writes a consistent copy (also while the app is in use) to
data/backups/. The copy is checked, and the newest KEEP copies stay. Account_Tool.bat puts one back.
PostgreSQL has its own tools for this, so nothing happens there.
"""
from __future__ import annotations

import datetime as dt
import sqlite3
from contextlib import closing
from pathlib import Path

from ..config import settings
from . import db

KEEP = 5
DUE_AFTER_HOURS = 20


def folder() -> Path:
    return Path(settings.data_dir) / "backups"


def live() -> Path:
    return Path(settings.data_dir) / "startupgauge.db"


def copies() -> list[Path]:
    """Newest first."""
    return sorted(folder().glob("startupgauge_*.db"), reverse=True)


def _healthy(path: Path) -> bool:
    try:
        with closing(sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)) as c:
            return c.execute("PRAGMA quick_check").fetchone()[0] == "ok" and bool(c.execute("SELECT count(*) FROM users").fetchone())
    except sqlite3.Error:
        return False


def _copy(source: Path, target: Path) -> None:
    with closing(sqlite3.connect(source)) as a, closing(sqlite3.connect(target)) as b:
        a.backup(b)
        b.execute("PRAGMA journal_mode=DELETE")          # one plain file, without -wal and -shm next to it


def back_up(force: bool = False) -> Path | None:
    """The new copy, or None when none was due (or the live file is itself damaged: a good copy is never replaced by a bad one)."""
    if db.IS_PG or not live().exists():
        return None
    old = copies()
    if old and not force and dt.datetime.now().timestamp() - old[0].stat().st_mtime < DUE_AFTER_HOURS * 3600:
        return None
    folder().mkdir(parents=True, exist_ok=True)
    unfinished = folder() / "unfinished.tmp"
    unfinished.unlink(missing_ok=True)
    _copy(live(), unfinished)
    if not _healthy(unfinished):
        unfinished.unlink(missing_ok=True)
        print("  WARNING: the database could not be copied safely. The older copies in data/backups are kept.")
        return None
    done = folder() / f"startupgauge_{dt.datetime.now():%Y%m%d_%H%M%S}.db"
    unfinished.replace(done)
    for extra in copies()[KEEP:]:
        extra.unlink(missing_ok=True)
    return done


def put_back(copy: Path) -> Path | None:
    """Replaces the live database by a copy. What was there is kept as before_restore.db. The app must be closed."""
    if not _healthy(copy):
        raise ValueError("This copy is damaged. Choose another one.")
    db.engine().dispose()
    kept = None
    if live().exists():
        kept = folder() / "before_restore.db"
        live().replace(kept)
    for left in ("-wal", "-shm"):
        Path(str(live()) + left).unlink(missing_ok=True)
    _copy(copy, live())
    return kept
