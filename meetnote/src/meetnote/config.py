"""JSON configuration manager for MeetNote."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path

from meetnote import (
    DEFAULT_SPEAKER_MIC,
    DEFAULT_SPEAKER_SYSTEM,
)


def config_dir() -> Path:
    base = Path(os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config"))
    return base / "meetnote"


def data_dir() -> Path:
    base = Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share"))
    return base / "meetnote"


def recordings_dir() -> Path:
    return data_dir() / "recordings"


def models_dir() -> Path:
    return data_dir() / "models"


def db_path() -> Path:
    return data_dir() / "meetings.db"


@dataclass
class Settings:
    capture_mode: str = "both"  # both | mic | system
    mic_device: str = "default"
    system_device: str = "default"
    audio_format: str = "flac"  # flac | wav | ogg
    keep_audio: bool = True

    whisper_model: str = "small"
    language: str = "es"  # auto | es | en | ...
    auto_transcribe: bool = True
    vad_filter: bool = True
    separate_speakers: bool = True
    speaker_mic_label: str = DEFAULT_SPEAKER_MIC
    speaker_system_label: str = DEFAULT_SPEAKER_SYSTEM
    cpu_threads: int = 0  # 0 = auto

    # Multi-speaker detection (ONNX WeSpeaker embeddings + clustering)
    diarization_enabled: bool = True
    diarization_num_speakers: int = 0  # 0 = auto
    diarization_threshold: float = 0.44  # cosine distance threshold for auto clustering

    # Live transcript preview while recording
    live_preview_enabled: bool = True
    live_preview_model: str = "base"
    live_preview_interval_sec: int = 6

    notifications: bool = True
    keep_in_background: bool = False
    window_width: int = 1120
    window_height: int = 720
    extra_notes_template: str = field(default="")


class ConfigManager:
    """Loads and persists MeetNote settings in XDG config storage."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or (config_dir() / "settings.json")
        self.settings = self._load()

    def _load(self) -> Settings:
        if not self.path.is_file():
            return Settings()
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            return Settings()
        if not isinstance(raw, dict):
            return Settings()
        defaults = asdict(Settings())
        filtered = {k: v for k, v in raw.items() if k in defaults}
        try:
            return Settings(**filtered)
        except TypeError:
            return Settings()

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(asdict(self.settings), ensure_ascii=False, indent=2)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(payload + "\n", encoding="utf-8")
        tmp.replace(self.path)

    def update(self, **kwargs: object) -> None:
        for key, value in kwargs.items():
            if hasattr(self.settings, key):
                setattr(self.settings, key, value)
        self.save()
