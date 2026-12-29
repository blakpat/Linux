"""SnapText: native Linux screen-capture OCR app."""

from pathlib import Path

APP_ID = "io.github.snaptext.App"
APP_NAME = "SnapText"
VERSION = "1.0.0"

CONFIG_DIR = Path.home() / ".config" / "snaptext"
DATA_DIR = Path.home() / ".local" / "share" / "snaptext"
CAPTURES_DIR = DATA_DIR / "captures"
DB_PATH = DATA_DIR / "history.db"
SETTINGS_PATH = CONFIG_DIR / "settings.json"
LAUNCHER_PATH = Path.home() / ".local" / "bin" / "snaptext"

OCR_LANGUAGES = [
    ("latin", "Español / Inglés / Europeo"),
    ("en", "Solo Inglés (rápido)"),
    ("ch", "Chino / Inglés"),
]

CAPTURE_MODES = [
    ("area", "Seleccionar área (directo)"),
    ("window", "Ventana activa"),
    ("fullscreen", "Pantalla completa"),
    ("portal", "Preguntar cada vez (diálogo del sistema)"),
]
