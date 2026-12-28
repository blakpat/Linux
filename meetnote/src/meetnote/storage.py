"""SQLite storage for recorded meetings, transcripts, and timestamped markers."""

from __future__ import annotations

import json
import shutil
import sqlite3
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from meetnote.config import db_path, recordings_dir


@dataclass
class TranscriptSegment:
    start: float
    end: float
    text: str
    speaker: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "start": round(float(self.start), 2),
            "end": round(float(self.end), 2),
            "text": self.text,
            "speaker": self.speaker,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TranscriptSegment:
        return cls(
            start=float(data.get("start", 0.0)),
            end=float(data.get("end", 0.0)),
            text=str(data.get("text", "")),
            speaker=str(data.get("speaker", "")),
        )


@dataclass
class MeetingMarker:
    time_sec: float
    text: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "time_sec": round(float(self.time_sec), 2),
            "text": self.text,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> MeetingMarker:
        return cls(
            time_sec=float(data.get("time_sec", 0.0)),
            text=str(data.get("text", "")),
        )


@dataclass
class MeetingRecord:
    id: int
    title: str
    created_at: str
    duration_sec: float
    source: str  # recording | import
    capture_mode: str  # both | mic | system | import
    status: str  # pending | transcribing | done | error
    audio_path: str
    mic_path: str
    system_path: str
    model: str
    language: str
    detected_language: str
    transcript_text: str
    segments: list[TranscriptSegment] = field(default_factory=list)
    notes: str = ""
    markers: list[MeetingMarker] = field(default_factory=list)
    pinned: bool = False
    error_message: str = ""


class MeetingStore:
    """Thread-safe SQLite repository for MeetNote meetings."""

    def __init__(self, path: Path | None = None, media_root: Path | None = None) -> None:
        self.path = path or db_path()
        self.media_root = media_root or recordings_dir()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.media_root.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            self._conn.executescript(
                """
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS meetings (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    duration_sec REAL NOT NULL DEFAULT 0,
                    source TEXT NOT NULL DEFAULT 'recording',
                    capture_mode TEXT NOT NULL DEFAULT 'both',
                    status TEXT NOT NULL DEFAULT 'pending',
                    audio_path TEXT NOT NULL DEFAULT '',
                    mic_path TEXT NOT NULL DEFAULT '',
                    system_path TEXT NOT NULL DEFAULT '',
                    model TEXT NOT NULL DEFAULT '',
                    language TEXT NOT NULL DEFAULT 'auto',
                    detected_language TEXT NOT NULL DEFAULT '',
                    transcript_text TEXT NOT NULL DEFAULT '',
                    segments_json TEXT NOT NULL DEFAULT '[]',
                    notes TEXT NOT NULL DEFAULT '',
                    markers_json TEXT NOT NULL DEFAULT '[]',
                    pinned INTEGER NOT NULL DEFAULT 0,
                    error_message TEXT NOT NULL DEFAULT ''
                );
                CREATE INDEX IF NOT EXISTS idx_meetings_created
                    ON meetings (pinned DESC, created_at DESC);
                """
            )
            self._conn.commit()

    @staticmethod
    def _row_to_record(row: sqlite3.Row) -> MeetingRecord:
        try:
            raw_segs = json.loads(row["segments_json"] or "[]")
            segments = [TranscriptSegment.from_dict(s) for s in raw_segs if isinstance(s, dict)]
        except Exception:
            segments = []
        try:
            raw_markers = json.loads(row["markers_json"] or "[]")
            markers = [MeetingMarker.from_dict(m) for m in raw_markers if isinstance(m, dict)]
        except Exception:
            markers = []
        return MeetingRecord(
            id=int(row["id"]),
            title=str(row["title"]),
            created_at=str(row["created_at"]),
            duration_sec=float(row["duration_sec"] or 0.0),
            source=str(row["source"]),
            capture_mode=str(row["capture_mode"]),
            status=str(row["status"]),
            audio_path=str(row["audio_path"] or ""),
            mic_path=str(row["mic_path"] or ""),
            system_path=str(row["system_path"] or ""),
            model=str(row["model"] or ""),
            language=str(row["language"] or "auto"),
            detected_language=str(row["detected_language"] or ""),
            transcript_text=str(row["transcript_text"] or ""),
            segments=segments,
            notes=str(row["notes"] or ""),
            markers=markers,
            pinned=bool(row["pinned"]),
            error_message=str(row["error_message"] or ""),
        )

    def create_meeting_dir(self, meeting_id: int) -> Path:
        folder = self.media_root / f"meeting-{meeting_id:05d}"
        folder.mkdir(parents=True, exist_ok=True)
        return folder

    def create(
        self,
        *,
        title: str,
        duration_sec: float = 0.0,
        source: str = "recording",
        capture_mode: str = "both",
        status: str = "pending",
        audio_path: str = "",
        mic_path: str = "",
        system_path: str = "",
        model: str = "",
        language: str = "es",
        markers: list[MeetingMarker] | None = None,
        notes: str = "",
    ) -> MeetingRecord:
        now_iso = datetime.now(timezone.utc).isoformat()
        markers_json = json.dumps([m.to_dict() for m in (markers or [])], ensure_ascii=False)
        with self._lock:
            cur = self._conn.execute(
                """
                INSERT INTO meetings (
                    title, created_at, duration_sec, source, capture_mode, status,
                    audio_path, mic_path, system_path, model, language, markers_json, notes
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    title,
                    now_iso,
                    float(duration_sec),
                    source,
                    capture_mode,
                    status,
                    audio_path,
                    mic_path,
                    system_path,
                    model,
                    language,
                    markers_json,
                    notes,
                ),
            )
            self._conn.commit()
            meeting_id = int(cur.lastrowid)
            row = self._conn.execute("SELECT * FROM meetings WHERE id = ?", (meeting_id,)).fetchone()
            return self._row_to_record(row)

    def get(self, meeting_id: int) -> MeetingRecord | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM meetings WHERE id = ?", (meeting_id,)).fetchone()
            return self._row_to_record(row) if row else None

    def list(self, *, search: str = "", pinned_only: bool = False) -> list[MeetingRecord]:
        clauses: list[str] = []
        params: list[Any] = []
        if pinned_only:
            clauses.append("pinned = 1")
        q = search.strip()
        if q:
            like = f"%{q}%"
            clauses.append("(title LIKE ? OR transcript_text LIKE ? OR notes LIKE ? OR markers_json LIKE ?)")
            params.extend([like, like, like, like])
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"SELECT * FROM meetings {where} ORDER BY pinned DESC, created_at DESC"
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
            return [self._row_to_record(r) for r in rows]

    def update(self, meeting_id: int, **fields: Any) -> MeetingRecord | None:
        allowed = {
            "title",
            "duration_sec",
            "capture_mode",
            "status",
            "audio_path",
            "mic_path",
            "system_path",
            "model",
            "language",
            "detected_language",
            "transcript_text",
            "notes",
            "pinned",
            "error_message",
        }
        assignments: list[str] = []
        params: list[Any] = []
        for key, value in fields.items():
            if key == "segments":
                assignments.append("segments_json = ?")
                params.append(
                    json.dumps(
                        [s.to_dict() if isinstance(s, TranscriptSegment) else s for s in value],
                        ensure_ascii=False,
                    )
                )
            elif key == "markers":
                assignments.append("markers_json = ?")
                params.append(
                    json.dumps(
                        [m.to_dict() if isinstance(m, MeetingMarker) else m for m in value],
                        ensure_ascii=False,
                    )
                )
            elif key in allowed:
                assignments.append(f"{key} = ?")
                params.append(int(value) if key == "pinned" else value)
        if not assignments:
            return self.get(meeting_id)
        params.append(meeting_id)
        with self._lock:
            self._conn.execute(
                f"UPDATE meetings SET {', '.join(assignments)} WHERE id = ?",
                params,
            )
            self._conn.commit()
            row = self._conn.execute("SELECT * FROM meetings WHERE id = ?", (meeting_id,)).fetchone()
            return self._row_to_record(row) if row else None

    def delete(self, meeting_id: int, *, delete_files: bool = True) -> None:
        record = self.get(meeting_id)
        with self._lock:
            self._conn.execute("DELETE FROM meetings WHERE id = ?", (meeting_id,))
            self._conn.commit()
        if delete_files and record:
            folder = self.media_root / f"meeting-{meeting_id:05d}"
            if folder.is_dir():
                shutil.rmtree(folder, ignore_errors=True)
            else:
                for p_str in (record.audio_path, record.mic_path, record.system_path):
                    if p_str:
                        p = Path(p_str)
                        if p.is_file() and self.media_root in p.parents:
                            p.unlink(missing_ok=True)

    def rename_speaker(self, meeting_id: int, old_name: str, new_name: str) -> MeetingRecord | None:
        """Rename a speaker across all segments of a meeting and sync plain text."""
        rec = self.get(meeting_id)
        if rec is None:
            return None
        clean_new = new_name.strip()
        if not clean_new or clean_new == old_name:
            return rec
        from meetnote.exporter import segments_to_plain_text

        updated_segs = [
            TranscriptSegment(
                start=s.start,
                end=s.end,
                text=s.text,
                speaker=(clean_new if s.speaker == old_name else s.speaker),
            )
            for s in rec.segments
        ]
        return self.update(
            meeting_id,
            segments=updated_segs,
            transcript_text=segments_to_plain_text(updated_segs),
        )

    def update_segment_speaker(
        self,
        meeting_id: int,
        segment_index: int,
        new_speaker: str,
    ) -> MeetingRecord | None:
        """Update speaker attribution for a single segment and sync plain text."""
        rec = self.get(meeting_id)
        if rec is None or not (0 <= segment_index < len(rec.segments)):
            return rec
        clean_new = new_speaker.strip()
        if not clean_new:
            return rec
        from meetnote.exporter import segments_to_plain_text

        updated_segs = list(rec.segments)
        target = updated_segs[segment_index]
        updated_segs[segment_index] = TranscriptSegment(
            start=target.start,
            end=target.end,
            text=target.text,
            speaker=clean_new,
        )
        return self.update(
            meeting_id,
            segments=updated_segs,
            transcript_text=segments_to_plain_text(updated_segs),
        )

    def close(self) -> None:
        with self._lock:
            self._conn.close()

