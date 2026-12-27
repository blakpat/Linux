"""Directory monitor for automatic screenshot OCR."""

from __future__ import annotations

import hashlib
import time
from collections.abc import Callable
from pathlib import Path

from gi.repository import Gio, GLib

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}


def _file_sha256(path: Path) -> str | None:
    try:
        h = hashlib.sha256()
        with path.open("rb") as fh:
            for chunk in iter(lambda: fh.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return None


class ScreenshotWatcher:
    """Watches a directory for new image files with debouncing and deduplication."""

    def __init__(self, on_image_detected: Callable[[str], None]) -> None:
        self._on_image_detected = on_image_detected
        self._monitor: Gio.FileMonitor | None = None
        self._signal_id: int | None = None
        self._watched_dir: Path | None = None
        self._pending_timers: dict[str, int] = {}
        self._recent_paths: dict[str, float] = {}
        self._recent_hashes: dict[str, float] = {}
        self._dedup_ttl = 12.0

    @property
    def watched_dir(self) -> str:
        return str(self._watched_dir) if self._watched_dir else ""

    def start(self, directory: str) -> bool:
        self.stop()
        target = Path(directory)
        if not target.is_dir():
            return False

        gfile = Gio.File.new_for_path(str(target))
        try:
            monitor = gfile.monitor_directory(Gio.FileMonitorFlags.NONE, None)
        except GLib.Error:
            return False

        self._monitor = monitor
        self._watched_dir = target
        self._signal_id = monitor.connect("changed", self._on_changed)
        return True

    def stop(self) -> None:
        for timer_id in list(self._pending_timers.values()):
            GLib.source_remove(timer_id)
        self._pending_timers.clear()

        if self._monitor is not None:
            if self._signal_id is not None:
                try:
                    self._monitor.disconnect(self._signal_id)
                except Exception:
                    pass
            try:
                self._monitor.cancel()
            except Exception:
                pass
        self._monitor = None
        self._signal_id = None
        self._watched_dir = None

    def mark_seen(self, path: str) -> None:
        """Record a path and its content hash so portal captures aren't double-processed."""
        now = time.monotonic()
        self._prune_cache(now)
        resolved = str(Path(path).resolve())
        self._recent_paths[resolved] = now
        digest = _file_sha256(Path(path))
        if digest:
            self._recent_hashes[digest] = now

    def _prune_cache(self, now: float) -> None:
        cutoff = now - self._dedup_ttl
        self._recent_paths = {k: v for k, v in self._recent_paths.items() if v >= cutoff}
        self._recent_hashes = {k: v for k, v in self._recent_hashes.items() if v >= cutoff}

    def _on_changed(
        self,
        _monitor: Gio.FileMonitor,
        file: Gio.File,
        _other_file: Gio.File | None,
        event_type: Gio.FileMonitorEvent,
    ) -> None:
        if event_type not in (
            Gio.FileMonitorEvent.CREATED,
            Gio.FileMonitorEvent.CHANGES_DONE_HINT,
            Gio.FileMonitorEvent.MOVED_IN,
        ):
            return

        path = file.get_path()
        if not path:
            return
        p = Path(path)
        if p.name.startswith(".") or p.suffix.lower() not in IMAGE_EXTENSIONS:
            return

        prev_timer = self._pending_timers.pop(path, None)
        if prev_timer is not None:
            GLib.source_remove(prev_timer)

        self._pending_timers[path] = GLib.timeout_add(450, self._handle_debounced, path)

    def _handle_debounced(self, path: str) -> bool:
        self._pending_timers.pop(path, None)
        p = Path(path)
        if not p.is_file():
            return False
        try:
            if p.stat().st_size == 0:
                return False
        except OSError:
            return False

        now = time.monotonic()
        self._prune_cache(now)
        resolved = str(p.resolve())
        if resolved in self._recent_paths:
            return False

        digest = _file_sha256(p)
        if digest and digest in self._recent_hashes:
            return False

        self._recent_paths[resolved] = now
        if digest:
            self._recent_hashes[digest] = now

        self._on_image_detected(str(p))
        return False
