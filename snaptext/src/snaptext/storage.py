"""SQLite-backed capture history storage for SnapText."""

from __future__ import annotations

import shutil
import sqlite3
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image

from snaptext import CAPTURES_DIR, DB_PATH


@dataclass
class CaptureRecord:
    id: int
    created_at: str
    source: str
    image_path: str
    raw_text: str
    edited_text: str
    language: str
    confidence: float
    pinned: bool
    char_count: int

    @property
    def display_text(self) -> str:
        return self.edited_text if self.edited_text is not None else self.raw_text


class HistoryStore:
    """Persistent capture history with managed image copies."""

    def __init__(self, db_path: Path = DB_PATH, captures_dir: Path = CAPTURES_DIR) -> None:
        self.db_path = Path(db_path)
        self.captures_dir = Path(captures_dir)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.captures_dir.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS captures (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TEXT NOT NULL,
                    source TEXT NOT NULL,
                    image_path TEXT NOT NULL,
                    raw_text TEXT NOT NULL,
                    edited_text TEXT NOT NULL,
                    language TEXT NOT NULL,
                    confidence REAL NOT NULL DEFAULT 0.0,
                    pinned INTEGER NOT NULL DEFAULT 0,
                    char_count INTEGER NOT NULL DEFAULT 0
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_captures_created_at ON captures(created_at DESC)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_captures_pinned ON captures(pinned DESC, id DESC)"
            )

    def _row_to_record(self, row: sqlite3.Row) -> CaptureRecord:
        return CaptureRecord(
            id=int(row["id"]),
            created_at=str(row["created_at"]),
            source=str(row["source"]),
            image_path=str(row["image_path"]),
            raw_text=str(row["raw_text"]),
            edited_text=str(row["edited_text"]),
            language=str(row["language"]),
            confidence=float(row["confidence"]),
            pinned=bool(row["pinned"]),
            char_count=int(row["char_count"]),
        )

    def _copy_image(self, source_image_path: str | Path) -> str:
        src = Path(source_image_path)
        target = self.captures_dir / f"{uuid.uuid4().hex}.png"
        try:
            with Image.open(src) as img:
                if img.mode not in ("RGB", "RGBA"):
                    img = img.convert("RGBA" if "A" in img.getbands() else "RGB")
                img.save(target, format="PNG")
        except Exception:
            shutil.copy2(src, target)
        return str(target)

    def add_capture(
        self,
        source_image_path: str | Path,
        raw_text: str,
        edited_text: str | None = None,
        *,
        source: str = "portal",
        language: str = "latin",
        confidence: float = 0.0,
        max_history: int = 200,
    ) -> CaptureRecord:
        stored_image = self._copy_image(source_image_path)
        final_text = raw_text if edited_text is None else edited_text
        created_at = datetime.now(timezone.utc).isoformat()
        char_count = len(final_text)

        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO captures (
                    created_at, source, image_path, raw_text, edited_text,
                    language, confidence, pinned, char_count
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?)
                """,
                (
                    created_at,
                    source,
                    stored_image,
                    raw_text,
                    final_text,
                    language,
                    float(confidence),
                    char_count,
                ),
            )
            new_id = int(cur.lastrowid)
            row = conn.execute("SELECT * FROM captures WHERE id = ?", (new_id,)).fetchone()

        self._prune_old(max_history)
        assert row is not None
        return self._row_to_record(row)

    def _prune_old(self, max_history: int) -> None:
        if max_history <= 0:
            return
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, image_path FROM captures
                WHERE pinned = 0
                ORDER BY id DESC
                LIMIT -1 OFFSET ?
                """,
                (int(max_history),),
            ).fetchall()
            if not rows:
                return
            ids = [int(r["id"]) for r in rows]
            paths = [str(r["image_path"]) for r in rows]
            placeholders = ",".join("?" for _ in ids)
            conn.execute(f"DELETE FROM captures WHERE id IN ({placeholders})", ids)
        for path in paths:
            self._remove_file_quietly(path)

    @staticmethod
    def _remove_file_quietly(path: str) -> None:
        try:
            p = Path(path)
            if p.exists():
                p.unlink()
        except OSError:
            pass

    def list_captures(
        self,
        query: str = "",
        pinned_only: bool = False,
        limit: int = 200,
    ) -> list[CaptureRecord]:
        clauses: list[str] = []
        params: list[object] = []

        if pinned_only:
            clauses.append("pinned = 1")

        cleaned_query = query.strip()
        if cleaned_query:
            like = f"%{cleaned_query}%"
            clauses.append("(edited_text LIKE ? OR raw_text LIKE ? OR source LIKE ?)")
            params.extend([like, like, like])

        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = (
            f"SELECT * FROM captures {where} "
            "ORDER BY pinned DESC, id DESC LIMIT ?"
        )
        params.append(int(limit))

        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [self._row_to_record(r) for r in rows]

    def get_capture(self, capture_id: int) -> CaptureRecord | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM captures WHERE id = ?", (int(capture_id),)).fetchone()
        return self._row_to_record(row) if row else None

    def update_text(self, capture_id: int, edited_text: str) -> CaptureRecord | None:
        char_count = len(edited_text)
        with self._connect() as conn:
            conn.execute(
                "UPDATE captures SET edited_text = ?, char_count = ? WHERE id = ?",
                (edited_text, char_count, int(capture_id)),
            )
            row = conn.execute("SELECT * FROM captures WHERE id = ?", (int(capture_id),)).fetchone()
        return self._row_to_record(row) if row else None

    def update_ocr_result(
        self,
        capture_id: int,
        raw_text: str,
        edited_text: str,
        language: str,
        confidence: float,
    ) -> CaptureRecord | None:
        char_count = len(edited_text)
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE captures
                SET raw_text = ?, edited_text = ?, language = ?, confidence = ?, char_count = ?
                WHERE id = ?
                """,
                (raw_text, edited_text, language, float(confidence), char_count, int(capture_id)),
            )
            row = conn.execute("SELECT * FROM captures WHERE id = ?", (int(capture_id),)).fetchone()
        return self._row_to_record(row) if row else None

    def toggle_pin(self, capture_id: int) -> CaptureRecord | None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE captures SET pinned = CASE WHEN pinned = 1 THEN 0 ELSE 1 END WHERE id = ?",
                (int(capture_id),),
            )
            row = conn.execute("SELECT * FROM captures WHERE id = ?", (int(capture_id),)).fetchone()
        return self._row_to_record(row) if row else None

    def delete_capture(self, capture_id: int) -> bool:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT image_path FROM captures WHERE id = ?", (int(capture_id),)
            ).fetchone()
            if not row:
                return False
            image_path = str(row["image_path"])
            conn.execute("DELETE FROM captures WHERE id = ?", (int(capture_id),))
        self._remove_file_quietly(image_path)
        return True

    def clear_unpinned(self) -> int:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT image_path FROM captures WHERE pinned = 0"
            ).fetchall()
            count = len(rows)
            if count:
                conn.execute("DELETE FROM captures WHERE pinned = 0")
        for row in rows:
            self._remove_file_quietly(str(row["image_path"]))
        return count
