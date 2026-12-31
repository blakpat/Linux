"""Configuration management for SnapText."""

from __future__ import annotations

import json
import subprocess
from dataclasses import asdict, dataclass, field
from pathlib import Path

from snaptext import CONFIG_DIR, SETTINGS_PATH


def detect_screenshots_dir() -> str:
    """Detect the default GNOME/Linux screenshots folder."""
    pictures_dir: Path | None = None
    try:
        out = subprocess.check_output(
            ["xdg-user-dir", "PICTURES"],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=2,
        ).strip()
        if out:
            pictures_dir = Path(out)
    except Exception:
        pictures_dir = None

    if pictures_dir is None or not pictures_dir.exists():
        for candidate_name in ("Imágenes", "Pictures"):
            candidate = Path.home() / candidate_name
            if candidate.exists():
                pictures_dir = candidate
                break

    if pictures_dir is None:
        pictures_dir = Path.home()

    for sub in ("Capturas de pantalla", "Screenshots"):
        sub_path = pictures_dir / sub
        if sub_path.is_dir():
            return str(sub_path)

    return str(pictures_dir)


@dataclass
class AppConfig:
    auto_copy: bool = True
    notify_on_capture: bool = True
    join_lines: bool = False
    strip_whitespace: bool = True
    ocr_language: str = "latin"
    keep_in_background: bool = True
    show_window_after_capture: bool = True
    capture_mode: str = "area"  # area | window | fullscreen | portal
    watch_screenshots_dir: bool = False
    watched_dir: str = field(default_factory=detect_screenshots_dir)
    max_history: int = 200

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "AppConfig":
        defaults = cls()
        valid_langs = {"latin", "en", "ch"}
        lang = str(data.get("ocr_language", defaults.ocr_language))
        if lang not in valid_langs:
            lang = defaults.ocr_language

        watched_dir = str(data.get("watched_dir") or defaults.watched_dir)
        max_history_raw = data.get("max_history", defaults.max_history)
        try:
            max_history = max(10, min(2000, int(max_history_raw)))
        except (TypeError, ValueError):
            max_history = defaults.max_history

        valid_modes = {"area", "window", "fullscreen", "portal"}
        capture_mode = str(data.get("capture_mode", defaults.capture_mode))
        if capture_mode not in valid_modes:
            capture_mode = defaults.capture_mode

        return cls(
            auto_copy=bool(data.get("auto_copy", defaults.auto_copy)),
            notify_on_capture=bool(data.get("notify_on_capture", defaults.notify_on_capture)),
            join_lines=bool(data.get("join_lines", defaults.join_lines)),
            strip_whitespace=bool(data.get("strip_whitespace", defaults.strip_whitespace)),
            ocr_language=lang,
            keep_in_background=bool(data.get("keep_in_background", defaults.keep_in_background)),
            show_window_after_capture=bool(
                data.get("show_window_after_capture", defaults.show_window_after_capture)
            ),
            capture_mode=capture_mode,
            watch_screenshots_dir=bool(
                data.get("watch_screenshots_dir", defaults.watch_screenshots_dir)
            ),
            watched_dir=watched_dir,
            max_history=max_history,
        )


class ConfigManager:
    """Loads and persists AppConfig JSON."""

    def __init__(self, settings_path: Path = SETTINGS_PATH) -> None:
        self.settings_path = Path(settings_path)
        self.config = self.load()

    def load(self) -> AppConfig:
        if not self.settings_path.exists():
            return AppConfig()
        try:
            raw = json.loads(self.settings_path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                return AppConfig.from_dict(raw)
        except Exception:
            pass
        return AppConfig()

    def save(self) -> None:
        self.settings_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.settings_path.with_suffix(".json.tmp")
        tmp.write_text(
            json.dumps(self.config.to_dict(), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        tmp.replace(self.settings_path)

    def update(self, **kwargs) -> AppConfig:
        for key, value in kwargs.items():
            if hasattr(self.config, key):
                setattr(self.config, key, value)
        self.save()
        return self.config
