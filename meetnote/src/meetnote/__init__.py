"""MeetNote — Record meetings and transcribe them offline on Linux."""

from __future__ import annotations

APP_ID = "io.github.meetnote.App"
APP_NAME = "MeetNote"
VERSION = "1.1.0"

# (code, display_label, approx_size_hint)
WHISPER_MODELS: list[tuple[str, str, str]] = [
    ("tiny", "Tiny (muy rápido)", "~75 MB"),
    ("base", "Base (rápido)", "~145 MB"),
    ("small", "Small (recomendado)", "~480 MB"),
    ("medium", "Medium (alta precisión)", "~1.5 GB"),
    ("large-v3-turbo", "Large v3 Turbo (máxima calidad)", "~1.6 GB"),
]

# Models offered for live preview while recording (fast CPU options)
LIVE_PREVIEW_MODELS: list[tuple[str, str, str]] = [
    ("tiny", "Tiny (mínima CPU)", "~75 MB"),
    ("base", "Base (recomendado)", "~145 MB"),
    ("small", "Small (alta calidad, más CPU)", "~480 MB"),
]

# (count, label) — 0 means automatic clustering by similarity threshold
DIARIZATION_SPEAKER_COUNTS: list[tuple[int, str]] = [
    (0, "Automático"),
    (2, "2 personas"),
    (3, "3 personas"),
    (4, "4 personas"),
    (5, "5 personas"),
    (6, "6 personas"),
]

# (code, display_label)
TRANSCRIPTION_LANGUAGES: list[tuple[str, str]] = [
    ("auto", "Automático"),
    ("es", "Español"),
    ("en", "Inglés"),
    ("ca", "Catalán"),
    ("fr", "Francés"),
    ("de", "Alemán"),
    ("pt", "Portugués"),
    ("it", "Italiano"),
]

# (code, display_label)
CAPTURE_MODES: list[tuple[str, str]] = [
    ("both", "Micrófono + Sistema (Reunión)"),
    ("mic", "Solo micrófono"),
    ("system", "Solo audio del sistema"),
]

# (code, display_label, extension)
AUDIO_FORMATS: list[tuple[str, str, str]] = [
    ("flac", "FLAC sin pérdida (compacto)", "flac"),
    ("wav", "WAV PCM (sin comprimir)", "wav"),
    ("ogg", "OGG Opus (muy ligero)", "ogg"),
]

SUPPORTED_AUDIO_EXTENSIONS = {
    ".wav",
    ".flac",
    ".ogg",
    ".oga",
    ".opus",
    ".mp3",
    ".m4a",
    ".aac",
    ".mp4",
    ".webm",
    ".mkv",
    ".mov",
    ".wma",
}

DEFAULT_SPEAKER_MIC = "Tú"
DEFAULT_SPEAKER_SYSTEM = "Reunión"
DEFAULT_SPEAKER_PREFIX = "Participante"
