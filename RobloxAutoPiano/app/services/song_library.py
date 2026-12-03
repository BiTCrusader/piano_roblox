"""Song Library and Settings persistence service backed by SQLite."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime
import json
from pathlib import Path
from typing import Dict, List, Optional

from app.core.piano_parser import TempoSettings
from app.database.db import Database


@dataclass
class SongRecord:
    id: Optional[int]
    title: str
    artist: str
    source_url: str
    notes: str
    bpm: int = 120
    speed: float = 1.0
    note_duration: float = 0.08
    note_delay: float = 0.14
    chord_delay: float = 0.0
    rest_duration: float = 0.15
    space_delay: float = 0.10
    hyphen_delay: float = 0.20
    newline_delay: float = 0.25
    is_favorite: bool = False
    play_count: int = 0
    last_played_at: str = ""
    created_at: str = ""
    updated_at: str = ""

    def to_tempo(self, countdown_seconds: int = 3) -> TempoSettings:
        return TempoSettings(
            bpm=self.bpm,
            speed=self.speed,
            note_duration=self.note_duration,
            note_delay=self.note_delay,
            chord_delay=self.chord_delay,
            rest_duration=self.rest_duration,
            space_delay=self.space_delay,
            hyphen_delay=self.hyphen_delay,
            newline_delay=self.newline_delay,
            countdown_seconds=countdown_seconds,
        )


class SongLibraryService:
    """CRUD, search, favorites, recently played, and TXT/JSON import/export."""

    def __init__(self, db: Optional[Database] = None) -> None:
        self.db = db or Database()

    def _row_to_song(self, row) -> SongRecord:
        return SongRecord(
            id=row["id"],
            title=row["title"],
            artist=row["artist"] or "",
            source_url=row["source_url"] or "",
            notes=row["notes"],
            bpm=int(row["bpm"]),
            speed=float(row["speed"]),
            note_duration=float(row["note_duration"]),
            note_delay=float(row["note_delay"]),
            chord_delay=float(row["chord_delay"]),
            rest_duration=float(row["rest_duration"]),
            space_delay=float(row["space_delay"]),
            hyphen_delay=float(row["hyphen_delay"]),
            newline_delay=float(row["newline_delay"]),
            is_favorite=bool(row["is_favorite"]),
            play_count=int(row["play_count"]),
            last_played_at=row["last_played_at"] or "",
            created_at=row["created_at"] or "",
            updated_at=row["updated_at"] or "",
        )

    def add_song(self, song: SongRecord) -> int:
        with self.db.connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO songs (
                    title, artist, source_url, notes,
                    bpm, speed, note_duration, note_delay, chord_delay,
                    rest_duration, space_delay, hyphen_delay, newline_delay,
                    is_favorite
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    song.title.strip() or "Untitled Song",
                    song.artist.strip(),
                    song.source_url.strip(),
                    song.notes,
                    song.bpm,
                    song.speed,
                    song.note_duration,
                    song.note_delay,
                    song.chord_delay,
                    song.rest_duration,
                    song.space_delay,
                    song.hyphen_delay,
                    song.newline_delay,
                    1 if song.is_favorite else 0,
                ),
            )
            conn.commit()
            return int(cur.lastrowid)

    def update_song(self, song: SongRecord) -> None:
        if song.id is None:
            raise ValueError("Cannot update song without id.")
        with self.db.connect() as conn:
            conn.execute(
                """
                UPDATE songs SET
                    title = ?, artist = ?, source_url = ?, notes = ?,
                    bpm = ?, speed = ?, note_duration = ?, note_delay = ?, chord_delay = ?,
                    rest_duration = ?, space_delay = ?, hyphen_delay = ?, newline_delay = ?,
                    is_favorite = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (
                    song.title.strip() or "Untitled Song",
                    song.artist.strip(),
                    song.source_url.strip(),
                    song.notes,
                    song.bpm,
                    song.speed,
                    song.note_duration,
                    song.note_delay,
                    song.chord_delay,
                    song.rest_duration,
                    song.space_delay,
                    song.hyphen_delay,
                    song.newline_delay,
                    1 if song.is_favorite else 0,
                    song.id,
                ),
            )
            conn.commit()

    def delete_song(self, song_id: int) -> None:
        with self.db.connect() as conn:
            conn.execute("DELETE FROM songs WHERE id = ?", (song_id,))
            conn.commit()

    def get_song(self, song_id: int) -> Optional[SongRecord]:
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM songs WHERE id = ?", (song_id,)).fetchone()
            return self._row_to_song(row) if row else None

    def list_songs(
        self,
        search: str = "",
        favorites_only: bool = False,
        recent_only: bool = False,
    ) -> List[SongRecord]:
        query = "SELECT * FROM songs WHERE 1=1"
        params: list = []
        if search.strip():
            like = f"%{search.strip()}%"
            query += " AND (title LIKE ? OR artist LIKE ? OR source_url LIKE ?)"
            params.extend([like, like, like])
        if favorites_only:
            query += " AND is_favorite = 1"
        if recent_only:
            query += " AND last_played_at != '' ORDER BY last_played_at DESC LIMIT 20"
        else:
            query += " ORDER BY is_favorite DESC, updated_at DESC, id DESC"

        with self.db.connect() as conn:
            rows = conn.execute(query, params).fetchall()
            return [self._row_to_song(r) for r in rows]

    def toggle_favorite(self, song_id: int) -> bool:
        song = self.get_song(song_id)
        if not song:
            return False
        new_val = not song.is_favorite
        with self.db.connect() as conn:
            conn.execute(
                "UPDATE songs SET is_favorite = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (1 if new_val else 0, song_id),
            )
            conn.commit()
        return new_val

    def record_played(self, song_id: int) -> None:
        now_iso = datetime.now().isoformat(timespec="seconds")
        with self.db.connect() as conn:
            conn.execute(
                """
                UPDATE songs
                SET play_count = play_count + 1, last_played_at = ?
                WHERE id = ?
                """,
                (now_iso, song_id),
            )
            conn.commit()

    def export_txt(self, song: SongRecord, file_path: Path) -> None:
        file_path.write_text(song.notes, encoding="utf-8")

    def import_txt(self, file_path: Path) -> SongRecord:
        content = file_path.read_text(encoding="utf-8")
        return SongRecord(
            id=None,
            title=file_path.stem,
            artist="",
            source_url="",
            notes=content,
        )

    def export_json(self, songs: List[SongRecord], file_path: Path) -> None:
        payload = [asdict(s) for s in songs]
        file_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    def import_json(self, file_path: Path) -> List[SongRecord]:
        data = json.loads(file_path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            data = [data]
        results: List[SongRecord] = []
        for item in data:
            results.append(
                SongRecord(
                    id=None,
                    title=str(item.get("title", file_path.stem)),
                    artist=str(item.get("artist", "")),
                    source_url=str(item.get("source_url", "")),
                    notes=str(item.get("notes", "")),
                    bpm=int(item.get("bpm", 120)),
                    speed=float(item.get("speed", 1.0)),
                    note_duration=float(item.get("note_duration", 0.08)),
                    note_delay=float(item.get("note_delay", 0.14)),
                    chord_delay=float(item.get("chord_delay", 0.0)),
                    rest_duration=float(item.get("rest_duration", 0.15)),
                    space_delay=float(item.get("space_delay", 0.10)),
                    hyphen_delay=float(item.get("hyphen_delay", 0.20)),
                    newline_delay=float(item.get("newline_delay", 0.25)),
                    is_favorite=bool(item.get("is_favorite", False)),
                )
            )
        return results

    def get_setting(self, key: str, default: str = "") -> str:
        with self.db.connect() as conn:
            row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
            return row["value"] if row else default

    def set_setting(self, key: str, value: str) -> None:
        with self.db.connect() as conn:
            conn.execute(
                """
                INSERT INTO settings (key, value) VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
                """,
                (key, value),
            )
            conn.commit()

    def get_all_settings(self) -> Dict[str, str]:
        with self.db.connect() as conn:
            rows = conn.execute("SELECT key, value FROM settings").fetchall()
            return {r["key"]: r["value"] for r in rows}
