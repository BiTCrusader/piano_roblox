"""SQLite local database manager for Roblox Auto Piano Player."""

from __future__ import annotations

from pathlib import Path
import sqlite3
from typing import Optional

from app.utils.logger import get_app_root


class Database:
    """Manages SQLite schema initialization and connections."""

    def __init__(self, db_path: Optional[Path] = None) -> None:
        if db_path is None:
            db_dir = get_app_root() / "app" / "database"
            db_dir.mkdir(parents=True, exist_ok=True)
            db_path = db_dir / "roblox_auto_piano.db"
        self.db_path = Path(db_path)
        self._init_schema()

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS songs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    artist TEXT DEFAULT '',
                    source_url TEXT DEFAULT '',
                    notes TEXT NOT NULL,
                    bpm INTEGER DEFAULT 120,
                    speed REAL DEFAULT 1.0,
                    note_duration REAL DEFAULT 0.08,
                    note_delay REAL DEFAULT 0.14,
                    chord_delay REAL DEFAULT 0.0,
                    rest_duration REAL DEFAULT 0.15,
                    space_delay REAL DEFAULT 0.10,
                    hyphen_delay REAL DEFAULT 0.20,
                    newline_delay REAL DEFAULT 0.25,
                    is_favorite INTEGER DEFAULT 0,
                    play_count INTEGER DEFAULT 0,
                    last_played_at TEXT DEFAULT '',
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
                """
            )
            conn.commit()
