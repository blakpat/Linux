#!/usr/bin/env python3
"""MiraBox Control core backend — framework-agnostic logic for the GTK4 UI.

No tkinter / Qt / GTK in this module. The UI owns profile mutation, scene/page
state, message boxes, device lifetime and status messages; this module owns
rendering, profile IO, device connection/upload, key-event handling and the
action executor.
"""
from __future__ import annotations

# Debian package installs the Python dependencies here. Source checkouts use venv.
from pathlib import Path

VENDOR = Path(__file__).resolve().parent / "vendor"
if VENDOR.exists():
    import sys
    sys.path.insert(0, str(VENDOR))

import hashlib
import hmac
import json
import logging
import ntpath
import os
import re
import shlex
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.request
import uuid
import webbrowser
import zipfile
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFont

import widgets

APP_NAME = "MiraBox Control"
APP_ROOT = Path(__file__).resolve().parent
APP_VERSION_FALLBACK = "0.6.25"
DEVICE_IO_LOCK = threading.RLock()
GITHUB_REPO = "blakpat/Linux"
RELEASE_TAG_PREFIX = "mirabox-control-v"
RELEASES_URL = f"https://github.com/{GITHUB_REPO}/releases"
RELEASES_API_URL = f"https://api.github.com/repos/{GITHUB_REPO}/releases?per_page=20"
DOWNLOAD_URL_PREFIX = f"https://github.com/{GITHUB_REPO}/releases/download/"
CONFIG_DIR = Path.home() / ".config" / "mirabox-control"
PORTAL_TOKEN_FILE = CONFIG_DIR / "portal-token.txt"
LOG_FILE = CONFIG_DIR / "app.log"
CONFIG_DIR.mkdir(parents=True, exist_ok=True)
logging.basicConfig(filename=LOG_FILE, level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
PROFILE = CONFIG_DIR / "profile.json"
ASSET_DIR = Path(__file__).resolve().parent / "assets" / "icons"
KEYS = 15
# HSV293S exposes 3 display-only secondary LCD slots on its vertical side bar
# via image keys 16, 17, 18 (top -> middle -> bottom; 80x80 JPEG on 293S).
SIDE_SLOTS = widgets.SIDE_SLOTS
SIDE_SLOT_TO_DEVICE_KEY = widgets.SIDE_SLOT_TO_DEVICE_KEY
SIDE_WIDGET_TYPES = widgets.SIDE_WIDGET_TYPES
SIDE_WIDGET_COLORS = widgets.SIDE_WIDGET_COLORS
default_side_widgets = widgets.default_side_widgets
normalize_side_widgets = widgets.normalize_side_widgets
normalize_widget_cfg = widgets.normalize_widget_cfg
# HSV293S / 293sV3 wire IDs run down columns from right to left, while 293 / 293V3 / M18
# already use logical row-major ordering (1..15) inside the StreamDock SDK.
VISUAL_TO_DEVICE_KEY_293S = (13, 10, 7, 4, 1, 14, 11, 8, 5, 2, 15, 12, 9, 6, 3)
VISUAL_TO_DEVICE_KEY_ROW = (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15)
VISUAL_TO_DEVICE_KEY = VISUAL_TO_DEVICE_KEY_293S
DEVICE_TO_VISUAL_KEY = {device: visual for visual, device in enumerate(VISUAL_TO_DEVICE_KEY, 1)}

SUPPORTED_DEVICES = {
    (0x5548, 0x6670): {"vid": 0x5548, "pid": 0x6670, "name": "MiraBox HSV293S", "short": "HSV293S", "keys": 15, "side_slots": 3, "key_size": 85, "side_size": 80, "visual_to_device": VISUAL_TO_DEVICE_KEY_293S, "tested": True},
    (0x6603, 0x1014): {"vid": 0x6603, "pid": 0x1014, "name": "MiraBox Stream Dock 293sV3", "short": "293sV3", "keys": 15, "side_slots": 3, "key_size": 96, "side_size": 96, "visual_to_device": VISUAL_TO_DEVICE_KEY_293S, "tested": False},
    (0x5500, 0x1001): {"vid": 0x5500, "pid": 0x1001, "name": "MiraBox Stream Dock 293", "short": "293", "keys": 15, "side_slots": 0, "key_size": 100, "side_size": 0, "visual_to_device": VISUAL_TO_DEVICE_KEY_ROW, "tested": False},
    (0x6603, 0x1005): {"vid": 0x6603, "pid": 0x1005, "name": "MiraBox Stream Dock 293V3", "short": "293V3", "keys": 15, "side_slots": 0, "key_size": 112, "side_size": 0, "visual_to_device": VISUAL_TO_DEVICE_KEY_ROW, "tested": False},
    (0x6603, 0x1006): {"vid": 0x6603, "pid": 0x1006, "name": "MiraBox Stream Dock 293V3", "short": "293V3", "keys": 15, "side_slots": 0, "key_size": 112, "side_size": 0, "visual_to_device": VISUAL_TO_DEVICE_KEY_ROW, "tested": False},
    (0x6603, 0x1010): {"vid": 0x6603, "pid": 0x1010, "name": "MiraBox Stream Dock 293V3", "short": "293V3", "keys": 15, "side_slots": 0, "key_size": 112, "side_size": 0, "visual_to_device": VISUAL_TO_DEVICE_KEY_ROW, "tested": False},
    (0x5548, 0x1000): {"vid": 0x5548, "pid": 0x1000, "name": "MiraBox Stream Dock M18", "short": "M18", "keys": 15, "side_slots": 0, "key_size": 64, "side_size": 0, "visual_to_device": VISUAL_TO_DEVICE_KEY_ROW, "tested": False},
    (0x6603, 0x1009): {"vid": 0x6603, "pid": 0x1009, "name": "MiraBox Stream Dock M18", "short": "M18", "keys": 15, "side_slots": 0, "key_size": 64, "side_size": 0, "visual_to_device": VISUAL_TO_DEVICE_KEY_ROW, "tested": False},
    (0x6603, 0x1012): {"vid": 0x6603, "pid": 0x1012, "name": "MiraBox Stream Dock M18", "short": "M18", "keys": 15, "side_slots": 0, "key_size": 64, "side_size": 0, "visual_to_device": VISUAL_TO_DEVICE_KEY_ROW, "tested": False},
}
DEFAULT_DEVICE_PROFILE = SUPPORTED_DEVICES[(0x5548, 0x6670)]
ACTIVE_DEVICE_PROFILE = dict(DEFAULT_DEVICE_PROFILE)


def get_device_profile(device_or_vid_pid):
    if isinstance(device_or_vid_pid, tuple) and len(device_or_vid_pid) == 2:
        key = (int(device_or_vid_pid[0]), int(device_or_vid_pid[1]))
    else:
        vid = int(getattr(device_or_vid_pid, "vendor_id", 0) or 0)
        pid = int(getattr(device_or_vid_pid, "product_id", 0) or 0)
        key = (vid, pid)
    return dict(SUPPORTED_DEVICES.get(key) or DEFAULT_DEVICE_PROFILE)


def set_active_device_profile(profile):
    global ACTIVE_DEVICE_PROFILE, VISUAL_TO_DEVICE_KEY, DEVICE_TO_VISUAL_KEY
    prof = dict(profile or DEFAULT_DEVICE_PROFILE)
    ACTIVE_DEVICE_PROFILE = prof
    v2d = tuple(prof.get("visual_to_device") or VISUAL_TO_DEVICE_KEY_293S)
    VISUAL_TO_DEVICE_KEY = v2d
    DEVICE_TO_VISUAL_KEY = {dev_k: vis for vis, dev_k in enumerate(v2d, 1)}
    return prof
BG = "#181a1d"
PANEL = "#202327"
PANEL2 = "#272a2e"
LINE = "#34383d"
TEXT = "#e4e6e8"
SUBTLE = "#9ba1a8"
ACCENT = "#54a9e8"
FUNCTIONS = [
    ("Navegación", "Crear carpeta", "folder"),
    ("Navegación", "Volver atrás", "back_scene"),
    ("Navegación", "Página anterior", "page_prev"),
    ("Navegación", "Página siguiente", "page_next"),
    ("Navegación", "Ir a página", "page_go"),
    ("Navegación", "Cambiar escena", "scene"),
    ("Sistema", "Abrir aplicación", "app"),
    ("Sistema", "Ejecutar comando / script", "command"),
    ("Sistema", "Abrir sitio web", "url"),
    ("Sistema", "Atajo de teclado", "hotkey"),
    ("Sistema", "Escribir texto", "text"),
    ("Sistema", "Secuencia de acciones", "sequence"),
    ("Multimedia", "Reproducir / Pausar", "media_play"),
    ("Multimedia", "Pista siguiente", "media_next"),
    ("Multimedia", "Pista anterior", "media_prev"),
    ("Multimedia", "Subir volumen", "volume_up"),
    ("Multimedia", "Bajar volumen", "volume_down"),
    ("Multimedia", "Silenciar audio", "mute"),
    ("Multimedia", "Silenciar micrófono", "mic_mute"),
    ("Dispositivo", "Subir brillo", "brightness_up"),
    ("Dispositivo", "Bajar brillo", "brightness_down"),
    ("Dispositivo", "Modo reposo (apagar luz)", "sleep"),
    ("Widgets", "Widget en vivo", "widget"),
]
CATALOG = {label: kind for _, label, kind in FUNCTIONS}
FUNCTION_ICONS = {
    "none": "action-unavailable-symbolic",
    "widget": "preferences-system-time-symbolic",
    "folder": "folder-new-symbolic",
    "back_scene": "go-previous-symbolic",
    "page_prev": "go-previous-symbolic",
    "page_next": "go-next-symbolic",
    "page_go": "go-jump-symbolic",
    "scene": "view-grid-symbolic",
    "app": "application-x-executable-symbolic",
    "command": "utilities-terminal-symbolic",
    "url": "web-browser-symbolic",
    "hotkey": "input-keyboard-symbolic",
    "text": "insert-text-symbolic",
    "sequence": "view-list-symbolic",
    "media_play": "media-playback-start-symbolic",
    "media_next": "media-skip-forward-symbolic",
    "media_prev": "media-skip-backward-symbolic",
    "volume_up": "audio-volume-high-symbolic",
    "volume_down": "audio-volume-low-symbolic",
    "mute": "audio-volume-muted-symbolic",
    "mic_mute": "microphone-sensitivity-muted-symbolic",
    "brightness_up": "display-brightness-symbolic",
    "brightness_down": "display-brightness-symbolic",
    "sleep": "weather-clear-night-symbolic",
}
KIND_DEFAULT_ICONS = {
    "folder": "folder",
    "back_scene": "page-prev",
    "page_prev": "page-prev",
    "page_next": "page-next",
    "page_go": "page-next",
    "scene": "window",
    "app": "monitor",
    "command": "terminal",
    "url": "firefox",
    "hotkey": "keyboard",
    "text": "document",
    "sequence": "layers",
    "media_play": "media-play",
    "media_next": "media-next",
    "media_prev": "media-prev",
    "volume_up": "volume-up",
    "volume_down": "volume-down",
    "mute": "mute",
    "mic_mute": "mic-mute",
    "brightness_up": "brightness",
    "brightness_down": "brightness",
    "sleep": "sleep",
}


def get_default_icon_for_kind(kind):
    """Return the bundled PNG path string for an action kind, or '' if none."""
    stem = KIND_DEFAULT_ICONS.get(kind, "")
    if not stem:
        return ""
    path = ASSET_DIR / f"{stem}.png"
    return str(path) if path.is_file() else ""


def is_bundled_icon(icon_path):
    """True if icon_path is empty or points to one of the bundled preset icons."""
    raw = str(icon_path or "").strip()
    if not raw:
        return True
    p = Path(raw)
    return p.parent.name == "icons" and (ASSET_DIR / p.name).is_file()


# Predefined ready-to-drop action/command templates grouped by tool/domain.
# Each entry maps onto an existing action kind so profile.json stays clean.
# Tuple: (group, label, kind, default_value, icon_stem, symbolic_icon)
QUICK_ACTIONS = [
    # Energía y sesión (Sistema)
    ("Sistema", "Bloquear sesión", "command", "loginctl lock-session", "lock", "system-lock-screen-symbolic"),
    ("Sistema", "Suspender equipo", "command", "systemctl suspend", "sleep", "weather-clear-night-symbolic"),
    ("Sistema", "Reiniciar equipo", "command", "systemctl reboot", "lock", "system-reboot-symbolic"),
    ("Sistema", "Apagar equipo", "command", "systemctl poweroff", "lock", "system-shutdown-symbolic"),
    # Docker
    ("Docker", "Contenedores (docker ps)", "command", 'gnome-terminal -- bash -c "docker ps -a; exec bash"', "server", "utilities-terminal-symbolic"),
    ("Docker", "Estadísticas (docker stats)", "command", 'gnome-terminal -- bash -c "docker stats; exec bash"', "monitor", "utilities-system-monitor-symbolic"),
    ("Docker", "Iniciar contenedor", "command", "docker start NOMBRE_CONTENEDOR", "server", "media-playback-start-symbolic"),
    ("Docker", "Detener contenedor", "command", "docker stop NOMBRE_CONTENEDOR", "server", "media-playback-stop-symbolic"),
    ("Docker", "Reiniciar contenedor", "command", "docker restart NOMBRE_CONTENEDOR", "server", "view-refresh-symbolic"),
    ("Docker", "Logs en vivo", "command", 'gnome-terminal -- bash -c "docker logs -f --tail 100 NOMBRE_CONTENEDOR; exec bash"', "terminal", "utilities-terminal-symbolic"),
    ("Docker", "Limpiar sin uso (prune)", "command", 'gnome-terminal -- bash -c "docker system prune; exec bash"', "server", "user-trash-symbolic"),
    # OBS Studio (launch flags + obs-cli WebSocket)
    ("OBS Studio", "Abrir OBS Studio", "app", "obs", "obs", "camera-video-symbolic"),
    ("OBS Studio", "Iniciar emitiendo", "command", "obs --startstreaming", "obs", "media-record-symbolic"),
    ("OBS Studio", "Iniciar grabando", "command", "obs --startrecording", "record", "media-record-symbolic"),
    ("OBS Studio", "Cámara virtual", "command", "obs --startvirtualcam", "obs", "camera-web-symbolic"),
    ("OBS Studio", "Alternar emisión (obs-cli)", "command", "obs-cli stream toggle", "record", "media-record-symbolic"),
    ("OBS Studio", "Alternar grabación (obs-cli)", "command", "obs-cli recording toggle", "record", "media-record-symbolic"),
    ("OBS Studio", "Pausar grabación (obs-cli)", "command", "obs-cli recording pause toggle", "media-play", "media-playback-pause-symbolic"),
    ("OBS Studio", "Cambiar escena (obs-cli)", "command", 'obs-cli scene switch "Escena 1"', "window", "view-grid-symbolic"),
    # Git
    ("Git", "Git status (terminal)", "command", 'gnome-terminal -- bash -c "git status; exec bash"', "git", "utilities-terminal-symbolic"),
    ("Git", "Git pull (escribir)", "text", "git pull", "git", "emblem-synchronizing-symbolic"),
    ("Git", "Git log reciente", "command", 'gnome-terminal -- bash -c "git log -n 15 --oneline --graph; exec bash"', "git", "utilities-terminal-symbolic"),
    ("Git", "Git diff resumido", "command", 'gnome-terminal -- bash -c "git diff --stat; exec bash"', "git", "utilities-terminal-symbolic"),
    ("Git", "Abrir GitHub", "url", "https://github.com/", "git", "web-browser-symbolic"),
    # GNOME y Sistema
    ("GNOME", "Bloquear pantalla", "hotkey", "Super+l", "lock", "system-lock-screen-symbolic"),
    ("GNOME", "Captura interactiva", "app", "screenshot", "screenshot", "applets-screenshooter-symbolic"),
    ("GNOME", "Vista de actividades", "hotkey", "Super_L", "window", "view-grid-symbolic"),
    ("GNOME", "Monitor del sistema", "app", "gnome-system-monitor", "monitor", "utilities-system-monitor-symbolic"),
    ("GNOME", "Alternar tema claro/oscuro", "command", 'cur=$(gsettings get org.gnome.desktop.interface color-scheme); if [ "$cur" = "\'prefer-dark\'" ]; then gsettings set org.gnome.desktop.interface color-scheme prefer-light; else gsettings set org.gnome.desktop.interface color-scheme prefer-dark; fi', "brightness", "weather-clear-night-symbolic"),
    ("GNOME", "Reiniciar audio (PipeWire)", "command", "systemctl --user restart pipewire pipewire-pulse wireplumber", "volume-up", "audio-volume-high-symbolic"),
    ("GNOME", "Ver IP y red", "command", 'gnome-terminal -- bash -c "ip -br a; exec bash"', "server", "network-wired-symbolic"),
]
VALUE_HINTS = {
    "none": "Sin parámetro",
    "app": "Comando o app (ej. obs, firefox)",
    "command": "Comando bash o ruta a script.sh",
    "url": "https://ejemplo.com",
    "hotkey": "Combinación (ej. ctrl+shift+m)",
    "text": "Texto que se escribirá",
    "page_go": "Número de página (ej. 2)",
    "scene": "Nombre de la escena destino",
    "folder": "Nombre de la carpeta",
    "back_scene": "Escena padre",
    "sleep": "Temporizador opcional (ej. 30s, 5m, 1m 30s o vacío = ahora)",
    "sequence": "Usa «Editar pasos…» para configurar",
}
PRESET_ICONS = {
    "obs":"obs", "twitch":"twitch", "youtube studio":"youtube", "youtube music":"youtube",
    "discord":"discord", "browser":"firefox", "firefox":"firefox", "zoom":"zoom", "google meet":"meet",
    "calendar":"calendar", "google drive":"drive", "spotify":"spotify", "gimp":"gimp", "kdenlive":"kdenlive", "vlc":"vlc",
    "files":"files", "terminal":"terminal", "calculator":"calculator", "text editor":"text-editor", "screenshot":"screenshot",
    "mute mic":"mic-mute", "mute audio":"mute", "play / pause":"media-play", "track next":"media-next", "track prev":"media-prev",
    "volume +":"volume-up", "volume −":"volume-down", "volume -":"volume-down", "copy":"keyboard", "paste":"keyboard",
    "cut":"keyboard", "undo":"keyboard", "redo":"keyboard", "save":"keyboard", "select all":"keyboard", "switch app":"keyboard",
    "next page":"page-next", "prev page":"page-prev", "brightness −":"brightness", "brightness +":"brightness",
    "pág. siguiente":"page-next", "pág. anterior":"page-prev", "brillo −":"brightness", "brillo +":"brightness",
    "silenciar mic":"mic-mute", "silenciar":"mute", "volumen −":"volume-down", "volumen +":"volume-up",
    "reproducir":"media-play", "anterior":"media-prev", "siguiente":"media-next", "captura":"screenshot",
    "archivos":"files", "navegador":"firefox", "calculadora":"calculator", "editor texto":"text-editor",
    "copiar":"keyboard", "pegar":"keyboard", "cortar":"keyboard", "deshacer":"keyboard",
    "rehacer":"keyboard", "guardar":"keyboard", "imprimir":"document", "cambiar app":"window",
    # Desarrollo
    "vs code":"code", "paleta":"code", "comentar":"code", "formatear":"code", "panel lateral":"window",
    "terminal int.":"terminal", "buscar":"search", "github":"git", "git status":"git", "git pull":"git",
    # Escritorio GNOME
    "actividades":"window", "ventana izq.":"window", "ventana der.":"window", "maximizar":"window",
    "escritorio -":"page-prev", "escritorio +":"page-next", "bloquear":"lock", "monitor":"monitor",
    # Streaming OBS escenas
    "iniciar directo":"record", "grabar":"record", "pausar grab.":"media-play",
    "escena 1":"window", "escena 2":"window", "escena 3":"window", "brb":"lock",
    "audio pc":"mute", "chat twitch":"twitch", "panel yt":"youtube",
    # Oficina
    "correo":"mail", "thunderbird":"mail", "writer":"document", "calc":"document",
    "pdf":"document", "saludo":"mail", "firma":"mail",
    # Diseño
    "inkscape":"layers", "figma":"layers", "zoom +":"search", "zoom −":"search", "zoom 100%":"search",
    "nueva capa":"layers", "exportar":"document", "pincel":"layers", "borrador":"layers", "pantalla comp.":"window",
    # Gaming
    "steam":"gamepad", "deafen":"mute",
    # Sistema y Homelab
    "ssh ejemplo":"server", "docker ps":"server", "panel web":"server", "red / ip":"server",
    "red / audio":"monitor", "ajustes":"monitor",
}


def preset(name, description, requirements, actions, linked_app=""):
    """Return a named 15-key scene template. Actions map 1-based key to kind/value."""
    return {"name": name, "description": description, "requirements": requirements, "actions": actions, "linked_app": linked_app}


PRESETS = [
    preset("Streaming · OBS Studio", "Atajos habituales para emitir y controlar audio. Los controles de escenas y emisión se dejan editables para que coincidan con tus hotkeys de OBS.", "OBS Studio y, opcionalmente, Firefox/Discord", {
        1:("OBS", "app", "obs"), 2:("Twitch", "url", "https://dashboard.twitch.tv/"), 3:("YouTube Studio", "url", "https://studio.youtube.com/"),
        4:("Mute mic", "mic_mute", ""), 5:("Play / pause", "media_play", ""), 6:("Track prev", "media_prev", ""), 7:("Track next", "media_next", ""),
        8:("Volume −", "volume_down", ""), 9:("Volume +", "volume_up", ""), 10:("Mute audio", "mute", ""), 11:("Discord", "app", "discord"),
        12:("Browser", "app", "firefox"), 13:("Next page", "page_next", ""), 14:("Prev page", "page_prev", ""), 15:("Brightness −", "brightness_down", ""),
    }, linked_app="obs"),
    preset("Streaming · Escenas OBS", "Complemento para directos: emisión, grabación y escenas mediante atajos configurables en OBS.", "Configura los mismos atajos en Ajustes → Atajos de OBS", {
        1:("Iniciar directo", "hotkey", "ctrl+alt+1"), 2:("Grabar", "hotkey", "ctrl+alt+2"), 3:("Pausar grab.", "hotkey", "ctrl+alt+3"),
        4:("Silenciar mic", "mic_mute", ""), 5:("Audio PC", "mute", ""), 6:("Escena 1", "hotkey", "ctrl+alt+4"),
        7:("Escena 2", "hotkey", "ctrl+alt+5"), 8:("Escena 3", "hotkey", "ctrl+alt+6"), 9:("BRB", "hotkey", "ctrl+alt+7"),
        10:("Captura", "app", "gnome-screenshot -i"), 11:("Chat twitch", "url", "https://dashboard.twitch.tv/"),
        12:("Panel yt", "url", "https://studio.youtube.com/"), 13:("Discord", "app", "discord"),
        14:("Pág. anterior", "page_prev", ""), 15:("Pág. siguiente", "page_next", ""),
    }, linked_app="obs"),
    preset("Reuniones · Meet y Zoom", "Abre herramientas de reunión y deja a mano los controles globales de audio.", "Firefox para Meet; Zoom si está instalado", {
        1:("Google Meet", "url", "https://meet.google.com/"), 2:("Zoom", "app", "zoom"), 3:("Calendar", "url", "https://calendar.google.com/"),
        4:("Mute mic", "mic_mute", ""), 5:("Volume −", "volume_down", ""), 6:("Volume +", "volume_up", ""), 7:("Mute audio", "mute", ""),
        8:("Google Drive", "url", "https://drive.google.com/drive/"), 9:("Discord", "app", "discord"), 10:("Browser", "app", "firefox"),
        11:("Switch app", "hotkey", "alt+Tab"), 12:("Screenshot", "app", "gnome-screenshot -i"), 13:("Play / pause", "media_play", ""),
        14:("Next page", "page_next", ""), 15:("Brightness −", "brightness_down", ""),
    }),
    preset("Productividad · Ubuntu", "Accesos rápidos a aplicaciones comunes, capturas y edición básica de texto.", "Aplicaciones habituales de Ubuntu", {
        1:("Firefox", "app", "firefox"), 2:("Files", "app", "nautilus"), 3:("Terminal", "app", "gnome-terminal"),
        4:("Text editor", "app", "gnome-text-editor"), 5:("Calculator", "app", "gnome-calculator"), 6:("Screenshot", "app", "gnome-screenshot -i"),
        7:("Copy", "hotkey", "ctrl+c"), 8:("Paste", "hotkey", "ctrl+v"), 9:("Cut", "hotkey", "ctrl+x"), 10:("Undo", "hotkey", "ctrl+z"),
        11:("Save", "hotkey", "ctrl+s"), 12:("Select all", "hotkey", "ctrl+a"), 13:("Switch app", "hotkey", "alt+Tab"),
        14:("Volume −", "volume_down", ""), 15:("Volume +", "volume_up", ""),
    }),
    preset("Desarrollo · VS Code y Terminal", "Atajos clave de VS Code, búsqueda global, Git y terminal integrado. Cambia automáticamente al enfocar VS Code.", "VS Code, Terminal y Git; edita los comandos si usas otro editor", {
        1:("VS Code", "app", "code"), 2:("Terminal", "app", "gnome-terminal"), 3:("GitHub", "url", "https://github.com/"),
        4:("Navegador", "app", "firefox"), 5:("Archivos", "app", "nautilus"), 6:("Paleta", "hotkey", "ctrl+shift+p"),
        7:("Buscar", "hotkey", "ctrl+shift+f"), 8:("Terminal int.", "hotkey", "ctrl+grave"), 9:("Comentar", "hotkey", "ctrl+slash"),
        10:("Formatear", "hotkey", "ctrl+shift+i"), 11:("Guardar", "hotkey", "ctrl+s"), 12:("Panel lateral", "hotkey", "ctrl+b"),
        13:("Git status", "text", "git status"), 14:("Git pull", "text", "git pull"), 15:("Cambiar app", "hotkey", "alt+Tab"),
    }, linked_app="code"),
    preset("Escritorio y ventanas · GNOME", "Navegación rápida de ventanas, escritorios virtuales, bloqueo de pantalla, volumen y brillo en Ubuntu GNOME.", "Ubuntu / GNOME con atajos por defecto", {
        1:("Actividades", "hotkey", "Super_L"), 2:("Cambiar app", "hotkey", "alt+Tab"), 3:("Bloquear", "hotkey", "Super+l"),
        4:("Captura", "app", "gnome-screenshot -i"), 5:("Monitor", "app", "gnome-system-monitor"), 6:("Ventana izq.", "hotkey", "Super+Left"),
        7:("Maximizar", "hotkey", "Super+Up"), 8:("Ventana der.", "hotkey", "Super+Right"), 9:("Escritorio -", "hotkey", "ctrl+alt+Left"),
        10:("Escritorio +", "hotkey", "ctrl+alt+Right"), 11:("Volumen −", "volume_down", ""), 12:("Volumen +", "volume_up", ""),
        13:("Silenciar", "mute", ""), 14:("Brillo −", "brightness_down", ""), 15:("Brillo +", "brightness_up", ""),
    }),
    preset("Oficina · Correo y documentos", "Correo, calendario, suite ofimática, acciones de edición y textos rápidos editables para respuestas frecuentes.", "Thunderbird o navegador web; LibreOffice opcional", {
        1:("Correo", "url", "https://mail.google.com/"), 2:("Calendar", "url", "https://calendar.google.com/"),
        3:("Google Drive", "url", "https://drive.google.com/drive/"), 4:("Writer", "app", "libreoffice --writer"),
        5:("Calc", "app", "libreoffice --calc"), 6:("Copiar", "hotkey", "ctrl+c"), 7:("Pegar", "hotkey", "ctrl+v"),
        8:("Deshacer", "hotkey", "ctrl+z"), 9:("Guardar", "hotkey", "ctrl+s"), 10:("Imprimir", "hotkey", "ctrl+p"),
        11:("Saludo", "text", "Hola, gracias por tu mensaje."), 12:("Firma", "text", "Un saludo,"),
        13:("Captura", "app", "gnome-screenshot -i"), 14:("Calculadora", "app", "gnome-calculator"), 15:("Silenciar mic", "mic_mute", ""),
    }),
    preset("Diseño · GIMP, Inkscape y Figma", "Accesos a editores gráficos y atajos frecuentes de zoom, capas, guardado y exportación.", "GIMP, Inkscape o Figma en el navegador", {
        1:("GIMP", "app", "gimp"), 2:("Inkscape", "app", "inkscape"), 3:("Figma", "url", "https://www.figma.com/"),
        4:("Guardar", "hotkey", "ctrl+s"), 5:("Exportar", "hotkey", "ctrl+shift+e"), 6:("Deshacer", "hotkey", "ctrl+z"),
        7:("Rehacer", "hotkey", "ctrl+shift+z"), 8:("Zoom −", "hotkey", "minus"), 9:("Zoom 100%", "hotkey", "1"),
        10:("Zoom +", "hotkey", "plus"), 11:("Nueva capa", "hotkey", "ctrl+shift+n"), 12:("Pincel", "hotkey", "p"),
        13:("Borrador", "hotkey", "shift+e"), 14:("Pantalla comp.", "hotkey", "F11"), 15:("Captura", "app", "gnome-screenshot -i"),
    }, linked_app="gimp"),
    preset("Edición multimedia", "Abre editores habituales y coloca a mano operaciones de guardar, deshacer y audio.", "Kdenlive, GIMP y VLC deben estar instalados para abrirlos", {
        1:("Kdenlive", "app", "kdenlive"), 2:("GIMP", "app", "gimp"), 3:("VLC", "app", "vlc"), 4:("Save", "hotkey", "ctrl+s"),
        5:("Undo", "hotkey", "ctrl+z"), 6:("Redo", "hotkey", "ctrl+shift+z"), 7:("Copy", "hotkey", "ctrl+c"),
        8:("Paste", "hotkey", "ctrl+v"), 9:("Play / pause", "media_play", ""), 10:("Track prev", "media_prev", ""),
        11:("Track next", "media_next", ""), 12:("Volume −", "volume_down", ""), 13:("Volume +", "volume_up", ""),
        14:("Mute audio", "mute", ""), 15:("Next page", "page_next", ""),
    }),
    preset("Música y podcast", "Controles multimedia y accesos a reproductores y bibliotecas de audio.", "Spotify opcional; las teclas multimedia controlan el reproductor activo", {
        1:("Spotify", "app", "spotify"), 2:("VLC", "app", "vlc"), 3:("YouTube Music", "url", "https://music.youtube.com/"),
        4:("Play / pause", "media_play", ""), 5:("Track prev", "media_prev", ""), 6:("Track next", "media_next", ""),
        7:("Volume −", "volume_down", ""), 8:("Volume +", "volume_up", ""), 9:("Mute audio", "mute", ""),
        10:("Browser", "app", "firefox"), 11:("Discord", "app", "discord"), 12:("Switch app", "hotkey", "alt+Tab"),
        13:("Next page", "page_next", ""), 14:("Prev page", "page_prev", ""), 15:("Brightness −", "brightness_down", ""),
    }),
    preset("Gaming · Steam y Discord", "Lanza Steam y Discord con controles rápidos de audio, micrófono, música, brillo y capturas.", "Steam y Discord; configura el atajo de Deafen en Discord si lo usas", {
        1:("Steam", "app", "steam"), 2:("Discord", "app", "discord"), 3:("Navegador", "app", "firefox"),
        4:("Silenciar mic", "mic_mute", ""), 5:("Deafen", "hotkey", "ctrl+shift+d"), 6:("Volumen −", "volume_down", ""),
        7:("Volumen +", "volume_up", ""), 8:("Silenciar", "mute", ""), 9:("Reproducir", "media_play", ""),
        10:("Anterior", "media_prev", ""), 11:("Siguiente", "media_next", ""), 12:("Captura", "app", "gnome-screenshot -i"),
        13:("Monitor", "app", "gnome-system-monitor"), 14:("Brillo −", "brightness_down", ""), 15:("Brillo +", "brightness_up", ""),
    }, linked_app="steam"),
    preset("Sistema y Homelab", "Plantilla pública para administración local: terminal, monitor, archivos y snippets editables de SSH, Docker y paneles web.", "Edita la URL del panel web y el comando SSH con tus propios datos", {
        1:("Terminal", "app", "gnome-terminal"), 2:("Monitor", "app", "gnome-system-monitor"), 3:("Archivos", "app", "nautilus"),
        4:("Editor texto", "app", "gnome-text-editor"), 5:("Ajustes", "app", "gnome-control-center"),
        6:("SSH ejemplo", "text", "ssh usuario@servidor"), 7:("Docker ps", "text", "docker ps"),
        8:("Red / IP", "text", "ip -br a"), 9:("Panel web", "url", "http://localhost:9000"),
        10:("Navegador", "app", "firefox"), 11:("Captura", "app", "gnome-screenshot -i"), 12:("Bloquear", "hotkey", "Super+l"),
        13:("Volumen −", "volume_down", ""), 14:("Volumen +", "volume_up", ""), 15:("Silenciar", "mute", ""),
    }),
]


def repair_saved_presets(data):
    """Restore bundled values/icons if an earlier UI refresh blanked preset fields."""
    templates = {item["name"]: item for item in PRESETS}
    for scene in data.get("scenes", {}).values():
        template = templates.get(scene.get("preset"))
        if not template or not scene.get("pages"): continue
        keys = scene["pages"][0].get("keys", {})
        for key, (label, kind, value) in template["actions"].items():
            item = keys.get(str(key), {})
            if item.get("kind") == kind and value and not item.get("value"):
                item["value"] = value
            icon_name = PRESET_ICONS.get(label.casefold(), "")
            icon_path = ASSET_DIR / f"{icon_name}.png" if icon_name else None
            if icon_path and icon_path.is_file() and (not item.get("icon") or not Path(item["icon"]).is_file()):
                item["icon"] = str(icon_path)
    return data


def key_default(i):
    return {"label": "", "kind": "none", "value": "", "icon": ""}


def blank_scene(name="Default"):
    return {"name": name, "linked_app": "", "pages": [{"name": "Page 1", "keys": {str(i): key_default(i) for i in range(1, KEYS + 1)}}], "page": 0}


def defaults():
    return {"selected_scene": "Default", "scenes": {"Default": blank_scene()}, "settings": {"brightness": 80, "show_titles": True, "title_position": "Bottom", "font_size": 11, "start_on_login": False, "start_minimized": False, "auto_check_updates": True, "background_image": "", "show_boot_logo_on_close": True, "show_splash_animation": True, "language": "auto", "sleep_timeout_seconds": 0, "minimize_to_tray": True, "side_widgets": default_side_widgets()}}


def parse_sleep_delay(value):
    """Parse a sleep delay string into non-negative seconds.

    Accepts empty/'0' (immediate), plain seconds ('30'), unit suffixes
    ('10s', '30 seg', '5m', '5 min', '1.5m', '1h', '1m 30s'), or clock
    format ('02:30', '1:05:00'). Raises ValueError on invalid input.
    """
    raw = str(value or "").strip().lower()
    if not raw:
        return 0
    if re.fullmatch(r"\d+(?:\.\d+)?", raw):
        sec = float(raw)
        if sec < 0:
            raise ValueError("El temporizador no puede ser negativo.")
        return min(86400, int(round(sec)))
    if re.fullmatch(r"\d+:\d{1,2}(?::\d{1,2})?", raw):
        parts = [int(p) for p in raw.split(":")]
        if len(parts) == 2:
            sec = parts[0] * 60 + parts[1]
        else:
            sec = parts[0] * 3600 + parts[1] * 60 + parts[2]
        return min(86400, max(0, sec))
    matches = list(re.finditer(r"(\d+(?:\.\d+)?)\s*(horas?|hrs?|h|minutos?|mins?|m|segundos?|segs?|secs?|s)", raw))
    if not matches or "".join(m.group(0) for m in matches).replace(" ", "") != raw.replace(" ", ""):
        raise ValueError(f"Tiempo no válido: «{value}». Usa ej. 30s, 5m, 1m 30s o 02:30.")
    total = 0.0
    for m in matches:
        num = float(m.group(1))
        unit = m.group(2)
        if unit.startswith("h"):
            total += num * 3600.0
        elif unit.startswith("m"):
            total += num * 60.0
        else:
            total += num
    return min(86400, max(0, int(round(total))))


def format_sleep_duration(seconds):
    """Format a duration in seconds as a concise human label."""
    sec = max(0, int(round(seconds)))
    if sec == 0:
        return "0 s"
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    parts = []
    if h:
        parts.append(f"{h} h")
    if m:
        parts.append(f"{m} min")
    if s:
        parts.append(f"{s} s")
    return " ".join(parts)


def format_countdown(seconds):
    """Format remaining countdown seconds as 'M:SS' or 'H:MM:SS' or '30 s'."""
    sec = max(0, int(round(seconds)))
    if sec < 60:
        return f"{sec} s"
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m}:{s:02d}"


def normalize(data):
    if not isinstance(data, dict): return defaults()
    # Migrate the first prototype's flat 15-key profile into a scene/page.
    if "scenes" not in data:
        scene = blank_scene()
        for i in range(1, KEYS + 1):
            old = data.get(str(i), {})
            if isinstance(old, dict):
                scene["pages"][0]["keys"][str(i)] = {"label": old.get("label", f"Key {i}"), "kind": old.get("kind", "none"), "value": old.get("value", ""), "icon": old.get("icon", "")}
        return {"selected_scene": "Default", "scenes": {"Default": scene}, "settings": defaults()["settings"]}
    result = defaults()
    result["settings"].update(data.get("settings", {}))
    result["settings"]["side_widgets"] = normalize_side_widgets(result["settings"].get("side_widgets"))
    result["scenes"] = data.get("scenes") or {"Default": blank_scene()}
    result["selected_scene"] = data.get("selected_scene", next(iter(result["scenes"])))
    if result["selected_scene"] not in result["scenes"]: result["selected_scene"] = next(iter(result["scenes"]))
    for name, scene in result["scenes"].items():
        scene.setdefault("name", name); scene.setdefault("linked_app", ""); scene.setdefault("page", 0)
        if not scene.get("pages"): scene["pages"] = blank_scene(name)["pages"]
        for page in scene["pages"]:
            page.setdefault("name", f"Page {scene['pages'].index(page) + 1}")
            page.setdefault("keys", {})
            for i in range(1, KEYS + 1):
                page["keys"].setdefault(str(i), key_default(i))
                page["keys"][str(i)].setdefault("icon", "")
    return result


def load_profile():
    try: return repair_saved_presets(normalize(json.loads(PROFILE.read_text(encoding="utf-8"))))
    except (OSError, ValueError, TypeError): return defaults()


def save_profile(data):
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    tmp = PROFILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(PROFILE)


def font(size, bold=False):
    options = (["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"] if bold else ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"])
    for path in options:
        # Avoid HarfBuzz/Raqm inside vendored Pillow wheels clashing with GTK4's system libharfbuzz.
        if Path(path).exists():
            return ImageFont.truetype(path, size, layout_engine=ImageFont.Layout.BASIC)
    return ImageFont.load_default()


# ---- Rendering (supersampled, alpha-masked) ----
_SS = 3  # supersample factor: render art at 3x, BOX-downscale to 85x85


def _is_asset_icon(icon_path):
    if not icon_path:
        return False
    try:
        return Path(icon_path).resolve().parent == ASSET_DIR.resolve()
    except OSError:
        return False


def _fit_cover(img, tw, th):
    src_ratio = img.width / max(1, img.height)
    dst_ratio = tw / max(1, th)
    if src_ratio > dst_ratio:
        new_w = max(1, int(img.height * dst_ratio))
        x0 = (img.width - new_w) // 2
        img = img.crop((x0, 0, x0 + new_w, img.height))
    else:
        new_h = max(1, int(img.width / dst_ratio))
        y0 = (img.height - new_h) // 2
        img = img.crop((0, y0, img.width, y0 + new_h))
    return img.resize((tw, th), Image.Resampling.LANCZOS)


@lru_cache(maxsize=64)
def _recolored_icon(icon_path, mtime):
    """Open the icon and thumbnail to 48*SS px.

    Only recolor near-black strokes on bundled icons (ASSET_DIR) so monochrome
    official marks stay legible on dark tiles. User/imported icons keep their
    original colors untouched (avoiding turning dark backgrounds or shadows white).
    """
    src = Path(icon_path)
    icon = Image.open(src).convert("RGBA")
    icon.thumbnail((48 * _SS, 48 * _SS), Image.Resampling.LANCZOS)
    if _is_asset_icon(src):
        pixels = icon.load()
        for py in range(icon.height):
            for px in range(icon.width):
                r, g, b, a = pixels[px, py]
                if a and max(r, g, b) < 70:
                    pixels[px, py] = (245, 247, 250, a)
    return icon


def _resolve_icon_path(icon_path):
    """Resolve bundled icon paths against the running ASSET_DIR first."""
    if not icon_path:
        return None
    src = Path(icon_path)
    # If profile.json points to an installed /opt/mirabox-control icon,
    # prefer the local ASSET_DIR copy so source runs show updated artwork.
    if src.parent.name == "icons" and (ASSET_DIR / src.name).is_file():
        return ASSET_DIR / src.name
    return src if src.is_file() else None


def get_preview_icon_path(icon_path):
    """Return a cached PNG path with near-black marks recolored for dark UI previews."""
    src = _resolve_icon_path(icon_path)
    if src is None:
        return None
    cache_dir = CONFIG_DIR / "cache-icons"
    cache_dir.mkdir(parents=True, exist_ok=True)
    mtime = src.stat().st_mtime
    digest = hashlib.sha1(f"{src.resolve()}|{mtime}|v2".encode("utf-8")).hexdigest()[:16]
    out = cache_dir / f"{src.stem}-{digest}.png"
    if not out.is_file():
        icon = _recolored_icon(str(src), mtime)
        icon.save(out, "PNG")
    return out


@lru_cache(maxsize=4)
def _wallpaper_canvas(bg_path, mtime):
    """Load, cover-crop to the 5x3 supersampled deck grid, and dim slightly for legibility."""
    tw, th = 5 * 85 * _SS, 3 * 85 * _SS
    img = Image.open(bg_path).convert("RGBA")
    src_ratio = img.width / max(1, img.height)
    dst_ratio = tw / th
    if src_ratio > dst_ratio:
        new_w = max(1, int(img.height * dst_ratio))
        x0 = (img.width - new_w) // 2
        img = img.crop((x0, 0, x0 + new_w, img.height))
    else:
        new_h = max(1, int(img.width / dst_ratio))
        y0 = (img.height - new_h) // 2
        img = img.crop((0, y0, img.width, y0 + new_h))
    img = img.resize((tw, th), Image.Resampling.LANCZOS)
    scrim = Image.new("RGBA", (tw, th), (16, 18, 22, 92))
    return Image.alpha_composite(img, scrim).convert("RGB")


def render_key(i, item, settings, snapshot=None, scene_name="", page_num=1, blink_phase=False, alert_eval=None):
    """Render the 85x85 key art and write it to CONFIG_DIR/preview-<i>.jpg (quality=92).

    Returns the output Path.
    """
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    if (item or {}).get("kind") == "widget":
        wcfg = widgets.normalize_widget_cfg(item.get("widget"), fallback_type="clock")
        return widgets.render_side_widget(
            f"key-{i}",
            wcfg,
            snapshot=snapshot,
            scene_name=scene_name,
            page_num=page_num,
            size=85,
            blink_phase=blink_phase,
            alert_eval=alert_eval,
            out_path=CONFIG_DIR / f"preview-{i}.jpg",
            config_dir=CONFIG_DIR,
            font_fn=font,
            fit_cover_fn=_fit_cover,
            ss=_SS,
            metrics=None if snapshot is not None else read_system_metrics(),
        )

    # Key art uses the official brand mark already bundled with each preset,
    # placed on a rich, high contrast tile so dark SVG marks remain legible.
    palettes = {
        "obs": ("#171a25", "#7656e8"), "twitch": ("#201638", "#9146ff"),
        "youtube": ("#261417", "#ff3347"), "discord": ("#171c36", "#5865f2"),
        "firefox": ("#271a12", "#ff7139"), "zoom": ("#14243c", "#2d8cff"),
        "meet": ("#132720", "#34a853"), "calendar": ("#16263b", "#4285f4"),
        "drive": ("#202718", "#53b66b"), "spotify": ("#10251c", "#1ed760"),
        "gimp": ("#272315", "#c49d48"), "kdenlive": ("#171c31", "#5c77ff"),
        "vlc": ("#2a1c12", "#ef8b24"),
        # Semantic palettes for utility / transport / device icons
        "media-play": ("#10261e", "#2ec27e"),
        "media-next": ("#10261e", "#2ec27e"),
        "media-prev": ("#10261e", "#2ec27e"),
        "volume-up": ("#142438", "#3584e4"),
        "volume-down": ("#142438", "#3584e4"),
        "mute": ("#2b171b", "#e01b24"),
        "mic-mute": ("#2b171b", "#e01b24"),
        "page-next": ("#1b2430", "#62a0ea"),
        "page-prev": ("#1b2430", "#62a0ea"),
        "brightness": ("#2b2210", "#e5a50a"),
        "keyboard": ("#1d1d34", "#9141ac"),
        "code": ("#132235", "#3584e4"),
        "git": ("#261915", "#e66100"),
        "search": ("#1b2430", "#62a0ea"),
        "lock": ("#2a1d17", "#ff7800"),
        "monitor": ("#122628", "#26a269"),
        "window": ("#1c2331", "#5e81ac"),
        "mail": ("#28181c", "#e01b24"),
        "document": ("#1c2330", "#77767b"),
        "server": ("#142529", "#0ea5a4"),
        "gamepad": ("#1d1a36", "#813d9c"),
        "layers": ("#231d2f", "#c061cb"),
        "record": ("#2b1619", "#e01b24"),
        "sleep": ("#15182b", "#7c6cf0"),
        "folder": ("#1c2432", "#3584e4"),
    }
    S = _SS
    W = H = 85 * S
    kind = item.get("kind", "none")
    raw_label = str(item.get("label") or "").strip()
    is_default_label = (not raw_label) or bool(re.fullmatch(r"(?:tecla|key)\s+\d+", raw_label, re.IGNORECASE))
    icon_path = _resolve_icon_path(item.get("icon", ""))
    has_icon = bool(icon_path and icon_path.is_file())
    is_empty = (kind == "none") and not has_icon and is_default_label

    bg_setting = str(settings.get("background_image", "") or "").strip()
    bg_file = Path(bg_setting) if bg_setting else None

    if is_empty and not (bg_file and bg_file.is_file()):
        # Unassigned keys with no icon or custom title render pure black
        # (matching an off physical LCD key) instead of a "Tecla X" placeholder.
        canvas = Image.new("RGB", (85, 85), (0, 0, 0))
        path = CONFIG_DIR / f"preview-{i}.jpg"
        canvas.save(path, quality=92)
        return path

    image = Image.new("RGB", (W, H), "#000000" if is_empty else "#15181d")
    draw = ImageDraw.Draw(image)
    icon_name = icon_path.stem.casefold() if icon_path else ""
    is_custom_icon = has_icon and not _is_asset_icon(icon_path)
    show_title_bar = bool(settings.get("show_titles", True) and has_icon and raw_label)
    base, glow = palettes.get(icon_name, ("#20252d", "#596a7d"))
    top = tuple(int(base[n:n+2], 16) for n in (1, 3, 5))
    accent = tuple(int(glow[n:n+2], 16) for n in (1, 3, 5))
    used_bg = False
    if bg_file and bg_file.is_file():
        try:
            wall = _wallpaper_canvas(str(bg_file), bg_file.stat().st_mtime)
            col, row = (i - 1) % 5, (i - 1) // 5
            crop = wall.crop((col * W, row * H, (col + 1) * W, (row + 1) * H))
            image.paste(crop, (0, 0))
            if not is_empty and not is_custom_icon:
                draw.rounded_rectangle((4 * S, 3 * S, 81 * S, 63 * S), radius=13 * S, outline=tuple(round(c * 0.85) for c in accent), width=S)
            used_bg = True
        except Exception as exc:
            logging.warning("Background image ignored (%s): %s", bg_file, exc)
    if is_empty and used_bg:
        canvas = image.resize((85, 85), Image.Resampling.BOX)
        path = CONFIG_DIR / f"preview-{i}.jpg"
        canvas.save(path, quality=92)
        return path

    if is_custom_icon:
        # User/imported artwork fills the button cleanly without the gray inset box.
        try:
            raw_icon = Image.open(icon_path).convert("RGBA")
            a_min, _a_max = raw_icon.getchannel("A").getextrema()
            if a_min >= 250:
                # Full-square opaque artwork: cover the entire 85x85 key edge-to-edge.
                full = _fit_cover(raw_icon, W, H)
                image.paste(full, (0, 0))
            else:
                # Transparent custom icon: place larger directly on dark surface or wallpaper.
                if not used_bg:
                    image = Image.new("RGB", (W, H), "#0c0e12")
                    draw = ImageDraw.Draw(image)
                if show_title_bar:
                    max_side = 58 * S
                    raw_icon.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
                    y_off = 22 * S if settings.get("title_position", "Bottom") == "Top" else 4 * S
                    avail_h = 60 * S
                else:
                    max_side = 75 * S
                    raw_icon.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
                    y_off = 0
                    avail_h = H
                image.paste(raw_icon, ((W - raw_icon.width) // 2, y_off + (avail_h - raw_icon.height) // 2), raw_icon)
        except Exception:
            pass
    else:
        if not used_bg:
            # Rounded inset with a subtle two-stop vertical gradient for bundled marks.
            for y in range(60 * S):
                t = y / (60 * S - 1)
                color = tuple(round(top[c] * (1 - t) + accent[c] * t * 0.62) for c in range(3))
                draw.line((4 * S, 3 * S + y, 81 * S, 3 * S + y), fill=color)
            draw.rounded_rectangle((4 * S, 3 * S, 81 * S, 63 * S), radius=13 * S, outline=tuple(round(c * 0.9) for c in accent), width=S)
        if has_icon:
            try:
                icon = _recolored_icon(str(icon_path), icon_path.stat().st_mtime)
                image.paste(icon, ((W - icon.width) // 2, 8 * S + (49 * S - icon.height) // 2), icon)
            except Exception: pass
        elif not is_default_label:
            draw.rounded_rectangle((13 * S, 9 * S, 72 * S, 66 * S), radius=9 * S, fill="#30353a")
            label = raw_label[:18]
            rows = [label[n:n+9] for n in range(0, len(label), 9)][:2]
            for row_idx, row in enumerate(rows):
                row_font = font(10 * S, True)
                box = draw.textbbox((0, 0), row, font=row_font)
                draw.text(((W - (box[2] - box[0])) / 2, 29 * S + row_idx * 13 * S), row, font=row_font, fill="#f2f2f2")

    if show_title_bar:
        on_top = settings.get("title_position", "Bottom") == "Top"
        if is_custom_icon:
            overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            ov_draw = ImageDraw.Draw(overlay)
            bar_box = (0, 0, W, 20 * S) if on_top else (0, 62 * S, W, H)
            ov_draw.rectangle(bar_box, fill=(8, 10, 14, 182))
            image = Image.alpha_composite(image.convert("RGBA"), overlay).convert("RGB")
            draw = ImageDraw.Draw(image)
        else:
            draw.rectangle((0, 0, W, 20 * S) if on_top else (0, 62 * S, W, H), fill="#111315")
        title = raw_label[:16]
        title_font = font(max(8, min(15, int(settings.get("font_size", 11)) - 2)) * S, True)
        bbox = draw.textbbox((0, 0), title, font=title_font)
        y = 4 * S if on_top else 67 * S
        draw.text(((W - (bbox[2] - bbox[0])) / 2, y), title, font=title_font, fill="#f2f2f2")
    # Clip the whole art to a soft rounded-rectangle canvas so tile corners
    # are rounded (gradient rows are no longer hard-clipped to a rectangle).
    art = image.convert("RGBA")
    mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, W - 1, H - 1), radius=13 * S, fill=255)
    art.putalpha(mask)
    outer = (0, 0, 0, 255) if is_custom_icon else (0x15, 0x18, 0x1d, 255)
    canvas = Image.alpha_composite(Image.new("RGBA", (W, H), outer), art)
    # StreamDock's model encoder owns the HSV293S rotation. Keep the artwork
    # upright here; pre-rotating it would make the physical key appear sideways.
    canvas = canvas.convert("RGB").resize((85, 85), Image.Resampling.BOX)
    path = CONFIG_DIR / f"preview-{i}.jpg"
    canvas.save(path, quality=92)
    return path


# ---- Vertical side-bar widgets (HSV293S slots 16, 17, 18) ----
_PREV_CPU_SAMPLE = None


def read_system_metrics():
    """Collect lightweight live Linux stats using stdlib only (no psutil)."""
    global _PREV_CPU_SAMPLE
    metrics = {"cpu": 0, "ram": 0, "temp": None, "disk": 0, "battery": None, "charging": False}

    # CPU % via /proc/stat delta
    try:
        first = Path("/proc/stat").read_text(encoding="utf-8").splitlines()[0].split()
        vals = [int(x) for x in first[1:9]]
        total = sum(vals)
        idle = vals[3] + (vals[4] if len(vals) > 4 else 0)
        if _PREV_CPU_SAMPLE is not None:
            prev_total, prev_idle = _PREV_CPU_SAMPLE
            dt = total - prev_total
            di = idle - prev_idle
            if dt > 0:
                metrics["cpu"] = max(0, min(100, int(round(100.0 * (dt - di) / dt))))
        _PREV_CPU_SAMPLE = (total, idle)
    except Exception:
        pass

    # RAM % via /proc/meminfo
    try:
        mem = {}
        for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
            parts = line.split()
            if len(parts) >= 2 and parts[0].rstrip(":") in ("MemTotal", "MemAvailable"):
                mem[parts[0].rstrip(":")] = int(parts[1])
        total_kb = mem.get("MemTotal", 0)
        avail_kb = mem.get("MemAvailable", total_kb)
        if total_kb > 0:
            metrics["ram"] = max(0, min(100, int(round(100.0 * (total_kb - avail_kb) / total_kb))))
    except Exception:
        pass

    # Temperature (°C) from thermal_zone
    try:
        temps = []
        for tp in Path("/sys/class/thermal").glob("thermal_zone*/temp"):
            try:
                raw = int(tp.read_text(encoding="utf-8").strip())
                if 10000 <= raw <= 115000:
                    temps.append(raw / 1000.0)
            except Exception:
                pass
        if temps:
            metrics["temp"] = int(round(max(temps)))
    except Exception:
        pass

    # Disk usage % for /
    try:
        du = shutil.disk_usage("/")
        if du.total > 0:
            metrics["disk"] = max(0, min(100, int(round(100.0 * du.used / du.total))))
    except Exception:
        pass

    # Battery % if present
    try:
        for bat in sorted(Path("/sys/class/power_supply").glob("BAT*")):
            cap = bat / "capacity"
            st = bat / "status"
            if cap.is_file():
                metrics["battery"] = max(0, min(100, int(cap.read_text(encoding="utf-8").strip())))
                if st.is_file():
                    metrics["charging"] = st.read_text(encoding="utf-8").strip().lower() in ("charging", "full")
                break
    except Exception:
        pass

    return metrics


def _hex_rgb(color_str, fallback=(0x54, 0xA9, 0xE8)):
    s = str(color_str or "").strip()
    if re.fullmatch(r"#[0-9a-fA-F]{6}", s):
        return (int(s[1:3], 16), int(s[3:5], 16), int(s[5:7], 16))
    return fallback


def _side_widget_signature(widget_cfg, metrics=None, scene_name="", page_num=1, blink_phase=False, alert_eval=None, *, snapshot=None, slot_key=""):
    """Return a hashable state tuple so unchanged widgets don't trigger USB writes."""
    return widgets.side_widget_signature(
        widget_cfg,
        snapshot=snapshot,
        scene_name=scene_name,
        page_num=page_num,
        blink_phase=blink_phase,
        alert_eval=alert_eval,
        slot_key=slot_key,
        metrics=metrics,
    )


def render_side_widget(slot, widget_cfg, metrics=None, scene_name="", page_num=1, size=None, blink_phase=False, alert_eval=None, *, snapshot=None, out_path=None):
    """Render one vertical side-bar widget tile to CONFIG_DIR/side-<slot>.jpg."""
    eff_size = int(size or ACTIVE_DEVICE_PROFILE.get("side_size") or 80)
    return widgets.render_side_widget(
        slot,
        widget_cfg,
        snapshot=snapshot,
        scene_name=scene_name,
        page_num=page_num,
        size=eff_size,
        blink_phase=blink_phase,
        alert_eval=alert_eval,
        out_path=out_path,
        config_dir=CONFIG_DIR,
        font_fn=font,
        fit_cover_fn=_fit_cover,
        ss=_SS,
        metrics=metrics,
    )


def upload_side_widget(device, slot, path, refresh=True):
    """Upload a single rendered side widget image to hardware slot 16, 17, or 18."""
    if not device or not (1 <= slot <= SIDE_SLOTS):
        return None
    hw_key = SIDE_SLOT_TO_DEVICE_KEY[slot - 1]
    try:
        with DEVICE_IO_LOCK:
            res = device.set_key_image(hw_key, str(path))
            if refresh and hasattr(device, "refresh"):
                device.refresh()
        logging.debug("side slot %s -> device key %s: set_key_image=%s (refresh=%s)", slot, hw_key, res, refresh)
        return res
    except Exception as exc:
        logging.warning("side slot %s upload failed: %s", slot, exc)
        return -1


def upload_side_widgets(device, items):
    """Upload one or more (slot, path) side widgets and flush once with refresh()."""
    return upload_mixed_widgets(device, (), items)


def upload_mixed_widgets(device, key_items=(), side_items=()):
    """Upload changed main-key widgets (1..15) and side widgets (1..3) with one refresh()."""
    has_side = int(ACTIVE_DEVICE_PROFILE.get("side_slots", 0) or 0) > 0
    eff_side = side_items if has_side else ()
    if not device or (not key_items and not eff_side):
        return []
    results = []
    try:
        with DEVICE_IO_LOCK:
            for key_num, path in (key_items or ()):
                if not (1 <= int(key_num) <= KEYS):
                    continue
                hw_key = VISUAL_TO_DEVICE_KEY[int(key_num) - 1]
                try:
                    res = device.set_key_image(hw_key, str(path))
                    results.append((f"key:{key_num}", res))
                    logging.debug("key widget %s -> device key %s: set_key_image=%s", key_num, hw_key, res)
                except Exception as exc:
                    results.append((f"key:{key_num}", -1))
                    logging.warning("key widget %s upload failed: %s", key_num, exc)
            for slot, path in (eff_side or ()):
                if not (1 <= int(slot) <= SIDE_SLOTS):
                    continue
                hw_key = SIDE_SLOT_TO_DEVICE_KEY[int(slot) - 1]
                try:
                    res = device.set_key_image(hw_key, str(path))
                    results.append((f"side:{slot}", res))
                    logging.debug("side slot %s -> device key %s: set_key_image=%s", slot, hw_key, res)
                except Exception as exc:
                    results.append((f"side:{slot}", -1))
                    logging.warning("side slot %s upload failed: %s", slot, exc)
            if hasattr(device, "refresh"):
                device.refresh()
                logging.debug("mixed widgets refreshed (%d item(s))", len(results))
    except Exception as exc:
        logging.warning("mixed widgets refresh failed: %s", exc)
    return results


def set_device_brightness(device, percent):
    """Thread-safe brightness update for the connected StreamDock device."""
    if not device:
        return False
    pct = max(0, min(100, int(round(percent))))
    try:
        with DEVICE_IO_LOCK:
            device.set_brightness(pct)
        return True
    except Exception as exc:
        logging.warning("set_brightness(%s) failed: %s", pct, exc)
        return False


def wake_device_hw(device, percent=80):
    """Thread-safe wake sequence: wakeScreen -> set_brightness -> refresh."""
    if not device:
        return False
    pct = max(10, min(100, int(round(percent))))
    try:
        with DEVICE_IO_LOCK:
            if hasattr(device, "wakeScreen"):
                device.wakeScreen()
            if hasattr(device, "set_brightness"):
                device.set_brightness(pct)
            if hasattr(device, "refresh"):
                device.refresh()
        logging.info("Device woken (brightness=%s%%)", pct)
        return True
    except Exception as exc:
        logging.warning("wake_device_hw failed: %s", exc)
        return False


# ---- Device layer (no tkinter) ----


def connect(callback=None, settings=None):
    """Connect to the MiraBox and return the device (or None on failure).

    Same logic as the app's _connect, plus an optional key callback.
    Lazy StreamDock import; no UI/events. On a missing device or error it logs
    and returns None — the caller surfaces the message.
    """
    try:
        from StreamDock.DeviceManager import DeviceManager
        manager = DeviceManager()
        devices = manager.enumerate()
        matched = [d for d in devices if (d.vendor_id, d.product_id) in SUPPORTED_DEVICES]
        # Prefer tested HSV293S if multiple supported decks are plugged in simultaneously.
        matched.sort(key=lambda d: (0 if SUPPORTED_DEVICES[(d.vendor_id, d.product_id)]["tested"] else 1))
        device = matched[0] if matched else None
        if device is None:
            logging.warning("No se detectó ningún MiraBox/StreamDock compatible (familia 15 teclas).")
            return None
        profile = set_active_device_profile(get_device_profile(device))
        if not device.open():
            raise RuntimeError("No se pudo abrir HID; comprueba permisos y cierra otra app del dispositivo.")
        device.init()
        # Register input handling immediately after init so image uploads
        # cannot delay or race the button reader.
        if callback is not None:
            device.set_key_callback(callback)
        device.set_brightness(int((settings or {}).get("brightness", 80)))
        logging.info(
            "Connected %s (%04x:%04x, side_slots=%s, tested=%s); key callback registered",
            profile["name"], profile["vid"], profile["pid"], profile["side_slots"], profile["tested"],
        )
        return device
    except Exception as exc:
        logging.exception("Connect failed: %s", exc)
        return None


def upload_device_keys(device, keys_provider, settings, key_numbers=None, snapshot=None, scene_name="", page_num=1, blink_phase=False):
    """Upload key artwork to the device.

    keys_provider: dict[str, item] or a callable returning it. Returns
    (errors_list, numbers_uploaded). errors_list holds keys that failed
    (result == -1 or exception); numbers_uploaded holds keys uploaded OK.
    """
    if not device:
        logging.warning("upload skipped: device not connected")
        return [], []
    numbers = list(key_numbers or range(1, KEYS + 1))
    keys = keys_provider() if callable(keys_provider) else keys_provider
    errors = []
    uploaded = []
    with DEVICE_IO_LOCK:
        for i in numbers:
            device_key = VISUAL_TO_DEVICE_KEY[i - 1]
            try:
                result = device.set_key_image(
                    device_key,
                    str(render_key(i, keys[str(i)], settings, snapshot=snapshot, scene_name=scene_name, page_num=page_num, blink_phase=blink_phase)),
                )
                logging.info("key %s -> device key %s: set_key_image=%s", i, device_key, result)
                if result == -1:
                    errors.append(i)
                else:
                    uploaded.append(i)
            except Exception as exc:
                errors.append(i)
                logging.exception("key %s -> device key %s FAILED: %s", i, device_key, exc)
        try:
            device.refresh()
            logging.info("device refreshed")
        except Exception as exc:
            logging.exception("device refresh failed: %s", exc)
    return errors, uploaded


def device_event_to_visual(event):
    """Map a StreamDock InputEvent to a visual key number (1..15), or None.

    Non-BUTTON events and events whose physical key is unmapped return None.
    Unmapped keys are logged as a warning, preserving the app's behavior.
    """
    try:
        if event is None or event.event_type.name != "BUTTON":
            return None
        device_key = int(event.key.value)
        visual = DEVICE_TO_VISUAL_KEY.get(device_key)
        if visual is None:
            logging.warning("Ignoring unmapped physical key %s", device_key)
        return visual
    except Exception:
        return None


class KeyEventTracker:
    """Last-action timestamps per key with a debounce window (default 0.25s)."""

    def __init__(self, debounce=0.25):
        self.debounce = debounce
        self._last = {}

    def allow(self, key, now=None):
        """Return True the first time a key fires within the debounce window."""
        now = time.monotonic() if now is None else now
        if now - self._last.get(key, 0) >= self.debounce:
            self._last[key] = now
            return True
        return False


def handle_device_event(event, tracker=None, callback=None):
    """Mirror of the app's key-event handler.

    Logs the HID event, maps it to a visual key, applies the debounce via
    tracker (if given), and calls callback(visual_key) when accepted.
    Returns the visual key number, or None if the event is ignored/failed.
    """
    try:
        logging.info("HID event type=%s key=%s state=%s", getattr(event.event_type, "name", event.event_type), getattr(event, "key", None), getattr(event, "state", None))
        visual = device_event_to_visual(event)
        if visual is None:
            return None
        if tracker is not None and not tracker.allow(visual):
            return None
        logging.info("Queueing physical key %s", visual)
        if callback is not None:
            callback(visual)
        return visual
    except Exception:
        logging.exception("Failed to decode key event")
        return None


def close_device_clean(device, settings=None, restore_boot=True):
    """Close device cleanly. When restore_boot is True and enabled in settings,
    wakes the backlight, clears volatile key icons, and notifies disconnect so
    the HSV293S displays its stored boot/standby logo with zero flash wear.
    """
    if device is None:
        return
    should_restore = bool(restore_boot and (settings or {}).get("show_boot_logo_on_close", True))
    if should_restore:
        try:
            brightness = max(5, int((settings or {}).get("brightness", 80)))
            with DEVICE_IO_LOCK:
                if hasattr(device, "wakeScreen"):
                    device.wakeScreen()
                if hasattr(device, "set_brightness"):
                    device.set_brightness(brightness)
                if hasattr(device, "clearAllIcon"):
                    device.clearAllIcon()
                if hasattr(device, "refresh"):
                    device.refresh()
        except Exception as exc:
            logging.warning("Failed to restore boot logo state on close: %s", exc)
    try:
        with DEVICE_IO_LOCK:
            device.close(notify=should_restore)
    except TypeError:
        with DEVICE_IO_LOCK:
            device.close()
    except Exception as exc:
        logging.warning("Error closing device: %s", exc)


def boot_logo(device, path):
    """Write the boot logo to the device. Returns True on success, False otherwise.

    UI takes care of confirmation/failure message boxes.
    """
    if not device:
        logging.warning("boot logo skipped: device not connected")
        return False
    try:
        with DEVICE_IO_LOCK:
            result = device.set_touchscreen_image(path)
        logging.info("boot logo written (result=%s)", result)
        return True
    except Exception as exc:
        logging.exception("boot logo failed: %s", exc)
        return False


# ---- Actions / executor layer (Wayland + X11) ----

_HOTKEY_ALIASES = {
    "ctrl": "Control_L", "control": "Control_L", "control_l": "Control_L", "control_r": "Control_R",
    "alt": "Alt_L", "alt_l": "Alt_L", "alt_r": "Alt_R",
    "shift": "Shift_L", "shift_l": "Shift_L", "shift_r": "Shift_R",
    "super": "Super_L", "meta": "Super_L", "win": "Super_L", "super_l": "Super_L", "super_r": "Super_R",
    "enter": "Return", "return": "Return",
    "esc": "Escape", "escape": "Escape",
    "tab": "Tab", "space": "space", "backspace": "BackSpace",
    "del": "Delete", "delete": "Delete", "ins": "Insert", "insert": "Insert",
    "home": "Home", "end": "End", "page_up": "Page_Up", "pageup": "Page_Up",
    "page_down": "Page_Down", "pagedown": "Page_Down",
    "left": "Left", "right": "Right", "up": "Up", "down": "Down",
    "plus": "plus", "minus": "minus", "grave": "grave", "slash": "slash",
    "backslash": "backslash", "comma": "comma", "period": "period",
    "semicolon": "semicolon", "apostrophe": "apostrophe", "equal": "equal",
    "bracketleft": "bracketleft", "bracketright": "bracketright",
    "print": "Print", "prtsc": "Print",
}

_FALLBACK_KEYSYMS = {
    "Control_L": 0xFFE3, "Control_R": 0xFFE4,
    "Alt_L": 0xFFE9, "Alt_R": 0xFFEA,
    "Shift_L": 0xFFE1, "Shift_R": 0xFFE2,
    "Super_L": 0xFFEB, "Super_R": 0xFFEC,
    "Return": 0xFF0D, "Escape": 0xFF1B, "Tab": 0xFF09, "space": 0x0020,
    "BackSpace": 0xFF08, "Delete": 0xFFFF, "Insert": 0xFF63,
    "Home": 0xFF50, "End": 0xFF57, "Page_Up": 0xFF55, "Page_Down": 0xFF56,
    "Left": 0xFF51, "Up": 0xFF52, "Right": 0xFF53, "Down": 0xFF54,
    "Print": 0xFF61,
    "plus": 0x002B, "minus": 0x002D, "grave": 0x0060, "slash": 0x002F,
    "backslash": 0x005C, "comma": 0x002C, "period": 0x002E,
    "semicolon": 0x003B, "apostrophe": 0x0027, "equal": 0x003D,
    "bracketleft": 0x005B, "bracketright": 0x005D,
}
for _fn in range(1, 13):
    _FALLBACK_KEYSYMS[f"F{_fn}"] = 0xFFBE + (_fn - 1)


def _is_wayland():
    return os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland" or bool(os.environ.get("WAYLAND_DISPLAY"))


def _get_gdk():
    try:
        import gi
        gi.require_version("Gdk", "4.0")
        from gi.repository import Gdk
        return Gdk
    except Exception:
        return None


def _get_gio_glib():
    from gi.repository import Gio, GLib
    return Gio, GLib


def _char_to_keysym(ch):
    if ch == "\n":
        return 0xFF0D
    if ch == "\t":
        return 0xFF09
    Gdk = _get_gdk()
    if Gdk is not None:
        kv = Gdk.unicode_to_keyval(ord(ch))
        if kv and kv != 0xFFFFFF:
            return int(kv)
    code = ord(ch)
    if 0x20 <= code <= 0x7E:
        return code
    return 0x01000000 | code


def _token_to_keysym(token):
    raw = str(token or "").strip()
    if not raw:
        raise ValueError("Tecla vacía en el atajo.")
    low = raw.casefold()
    if low in _HOTKEY_ALIASES:
        canonical = _HOTKEY_ALIASES[low]
    elif re.fullmatch(r"f([1-9]|1[0-2])", low):
        canonical = f"F{low[1:]}"
    else:
        canonical = raw

    Gdk = _get_gdk()
    if Gdk is not None:
        kv = Gdk.keyval_from_name(canonical)
        if kv and kv != 0xFFFFFF:
            return canonical, int(kv)
        if len(canonical) == 1:
            kv = Gdk.unicode_to_keyval(ord(canonical))
            if kv and kv != 0xFFFFFF:
                return canonical, int(kv)

    if canonical in _FALLBACK_KEYSYMS:
        return canonical, _FALLBACK_KEYSYMS[canonical]
    if len(canonical) == 1:
        return canonical, _char_to_keysym(canonical)
    raise ValueError(f"Tecla no reconocida en el atajo: «{raw}».")


def parse_hotkey(combo):
    """Parse 'ctrl+shift+s' into a list of (canonical_name, x11_keysym)."""
    raw = str(combo or "").strip()
    if not raw:
        raise ValueError("Configura un atajo de teclado en el campo Valor.")
    parts = [p.strip() for p in raw.split("+") if p.strip()]
    if not parts:
        raise ValueError("Configura un atajo de teclado válido (ej. ctrl+s).")
    return [_token_to_keysym(p) for p in parts]


def _xdotool(*args):
    binary = shutil.which("xdotool")
    if not binary:
        raise RuntimeError("Instala xdotool para esta acción (sudo apt install xdotool).")
    subprocess.run([binary, *args], check=True, timeout=10)


def trigger_screenshot():
    """Open interactive screenshot UI via XDG Desktop Portal (Wayland-native) or gnome-screenshot."""
    try:
        Gio, GLib = _get_gio_glib()
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        options = GLib.Variant("a{sv}", {"interactive": GLib.Variant("b", True)})
        bus.call_sync(
            "org.freedesktop.portal.Desktop",
            "/org/freedesktop/portal/desktop",
            "org.freedesktop.portal.Screenshot",
            "Screenshot",
            GLib.Variant("(sa{sv})", ("", options)),
            None,
            Gio.DBusCallFlags.NONE,
            5000,
            None,
        )
        return
    except Exception as exc:
        logging.warning("Screenshot portal unavailable, falling back: %s", exc)
    gs = shutil.which("gnome-screenshot")
    if gs:
        subprocess.Popen(
            [gs, "-i"],
            start_new_session=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return
    raise RuntimeError("No se pudo abrir la captura de pantalla (ni el portal de escritorio ni gnome-screenshot están disponibles).")


def _gnome_direct_hotkey(combo):
    """Handle common GNOME Shell shortcuts directly over D-Bus without RemoteDesktop prompts."""
    norm = "+".join(p.strip().casefold() for p in str(combo or "").split("+") if p.strip())
    if norm in ("super+l", "super_l+l", "meta+l", "win+l"):
        try:
            Gio, _GLib = _get_gio_glib()
            bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            bus.call_sync(
                "org.gnome.ScreenSaver",
                "/org/gnome/ScreenSaver",
                "org.gnome.ScreenSaver",
                "Lock",
                None,
                None,
                Gio.DBusCallFlags.NONE,
                3000,
                None,
            )
            return True
        except Exception:
            if shutil.which("loginctl"):
                subprocess.run(["loginctl", "lock-session"], check=True, timeout=5)
                return True
    if norm in ("super", "super_l", "super_r"):
        try:
            Gio, GLib = _get_gio_glib()
            bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            res = bus.call_sync(
                "org.gnome.Shell",
                "/org/gnome/Shell",
                "org.freedesktop.DBus.Properties",
                "Get",
                GLib.Variant("(ss)", ("org.gnome.Shell", "OverviewActive")),
                None,
                Gio.DBusCallFlags.NONE,
                3000,
                None,
            )
            current = bool(res.unpack()[0])
            bus.call_sync(
                "org.gnome.Shell",
                "/org/gnome/Shell",
                "org.freedesktop.DBus.Properties",
                "Set",
                GLib.Variant("(ssv)", ("org.gnome.Shell", "OverviewActive", GLib.Variant("b", not current))),
                None,
                Gio.DBusCallFlags.NONE,
                3000,
                None,
            )
            return True
        except Exception as exc:
            logging.warning("GNOME Overview D-Bus failed: %s", exc)
    if norm in ("print", "prtsc"):
        trigger_screenshot()
        return True
    return False


class _PortalKeyboard:
    """Wayland RemoteDesktop Portal v2 keyboard injector with persistent restore_token."""

    def __init__(self):
        self._lock = threading.Lock()
        self._session_handle = None
        self._bus = None
        self._token_seq = 0

    def _next_token(self, prefix):
        self._token_seq += 1
        return f"mirabox_{prefix}_{os.getpid()}_{self._token_seq}_{int(time.time() * 1000) % 100000}"

    def _load_restore_token(self):
        try:
            if PORTAL_TOKEN_FILE.is_file():
                tok = PORTAL_TOKEN_FILE.read_text(encoding="utf-8").strip()
                return tok or None
        except OSError:
            pass
        return None

    def _save_restore_token(self, token):
        if not token:
            return
        try:
            CONFIG_DIR.mkdir(parents=True, exist_ok=True)
            PORTAL_TOKEN_FILE.write_text(token, encoding="utf-8")
            os.chmod(PORTAL_TOKEN_FILE, 0o600)
        except OSError:
            pass

    def _portal_call(self, method, params, handle_token, timeout_s=30):
        Gio, GLib = _get_gio_glib()
        bus = self._bus
        sender = bus.get_unique_name().lstrip(":").replace(".", "_")
        req_path = f"/org/freedesktop/portal/desktop/request/{sender}/{handle_token}"

        ctx = GLib.MainContext.new()
        loop = GLib.MainLoop.new(ctx, False)
        outcome = {"done": False, "code": None, "results": None}

        def on_response(_conn, _sender, _obj, _iface, _sig, parameters, _user_data=None):
            code, results = parameters.unpack()
            outcome["code"] = code
            outcome["results"] = results
            outcome["done"] = True
            loop.quit()

        sub_id = bus.signal_subscribe(
            "org.freedesktop.portal.Desktop",
            "org.freedesktop.portal.Request",
            "Response",
            req_path,
            None,
            Gio.DBusSignalFlags.NO_MATCH_RULE,
            on_response,
            None,
        )
        # Ensure we use the thread-default context so signal callbacks run on our local loop.
        ctx.push_thread_default()
        try:
            bus.call_sync(
                "org.freedesktop.portal.Desktop",
                "/org/freedesktop/portal/desktop",
                "org.freedesktop.portal.RemoteDesktop",
                method,
                params,
                None,
                Gio.DBusCallFlags.NONE,
                10000,
                None,
            )

            def on_timeout():
                if not outcome["done"]:
                    loop.quit()
                return False

            timer = GLib.timeout_source_new_seconds(timeout_s)
            timer.set_callback(lambda *_a: on_timeout())
            timer.attach(ctx)
            loop.run()
            timer.destroy()
        finally:
            ctx.pop_thread_default()
            bus.signal_unsubscribe(sub_id)

        if not outcome["done"]:
            raise RuntimeError("Tiempo de espera agotado esperando el permiso de teclado de GNOME.")
        if outcome["code"] != 0:
            raise RuntimeError(
                "Permiso de teclado cancelado en GNOME. Vuelve a pulsar la tecla y acepta el diálogo del sistema."
            )
        return outcome["results"] or {}

    def _ensure_session(self):
        Gio, GLib = _get_gio_glib()
        if self._session_handle and self._bus is not None:
            return self._bus, self._session_handle
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        self._bus = bus

        # 1. CreateSession
        ht = self._next_token("req")
        st = self._next_token("sess")
        opts = {
            "handle_token": GLib.Variant("s", ht),
            "session_handle_token": GLib.Variant("s", st),
        }
        res = self._portal_call("CreateSession", GLib.Variant("(a{sv})", (opts,)), ht, timeout_s=10)
        session_handle = str(res.get("session_handle", ""))
        if not session_handle:
            raise RuntimeError("El portal RemoteDesktop no devolvió una sesión válida.")

        # 2. SelectDevices (1 = KEYBOARD, persist_mode = 2 -> persist until revoked)
        ht = self._next_token("sel")
        sel_opts = {
            "handle_token": GLib.Variant("s", ht),
            "types": GLib.Variant("u", 1),
            "persist_mode": GLib.Variant("u", 2),
        }
        restore_token = self._load_restore_token()
        if restore_token:
            sel_opts["restore_token"] = GLib.Variant("s", restore_token)
        self._portal_call("SelectDevices", GLib.Variant("(oa{sv})", (session_handle, sel_opts)), ht, timeout_s=10)

        # 3. Start (may show one-time GNOME permission dialog; subsequent calls reuse restore_token)
        ht = self._next_token("start")
        start_opts = {"handle_token": GLib.Variant("s", ht)}
        start_res = self._portal_call("Start", GLib.Variant("(osa{sv})", (session_handle, "", start_opts)), ht, timeout_s=30)
        new_token = start_res.get("restore_token")
        if new_token:
            self._save_restore_token(str(new_token))

        self._session_handle = session_handle
        logging.info("RemoteDesktop portal session established")
        return bus, session_handle

    def _notify_keysym(self, bus, session_handle, keysym, state, sync=True):
        Gio, GLib = _get_gio_glib()
        args = (
            "org.freedesktop.portal.Desktop",
            "/org/freedesktop/portal/desktop",
            "org.freedesktop.portal.RemoteDesktop",
            "NotifyKeyboardKeysym",
            GLib.Variant("(oa{sv}iu)", (session_handle, {}, int(keysym), int(state))),
            None,
            Gio.DBusCallFlags.NONE,
            3000,
            None,
        )
        if sync:
            bus.call_sync(*args)
        else:
            bus.call(*args, None, None)

    def _invalidate(self):
        self._session_handle = None

    def send_hotkey(self, keysyms):
        with self._lock:
            for attempt in range(2):
                try:
                    bus, session = self._ensure_session()
                    for ks in keysyms:
                        self._notify_keysym(bus, session, ks, 1)
                        time.sleep(0.012)
                    for ks in reversed(keysyms):
                        self._notify_keysym(bus, session, ks, 0)
                        time.sleep(0.012)
                    return
                except RuntimeError:
                    self._invalidate()
                    raise
                except Exception as exc:
                    self._invalidate()
                    if attempt == 1:
                        raise RuntimeError(f"Error enviando atajo por Wayland Portal: {exc}") from exc

    def send_text(self, text):
        with self._lock:
            for attempt in range(2):
                try:
                    bus, session = self._ensure_session()
                    # Sync on the first keystroke to detect stale sessions and trigger retry;
                    # pipeline the rest asynchronously over the FIFO D-Bus socket for near-instant typing.
                    for idx, ch in enumerate(text):
                        ks = _char_to_keysym(ch)
                        self._notify_keysym(bus, session, ks, 1, sync=(idx == 0))
                        self._notify_keysym(bus, session, ks, 0, sync=False)
                    bus.flush_sync(None)
                    return
                except RuntimeError:
                    self._invalidate()
                    raise
                except Exception as exc:
                    self._invalidate()
                    if attempt == 1:
                        raise RuntimeError(f"Error escribiendo texto por Wayland Portal: {exc}") from exc


_PORTAL_KB = _PortalKeyboard()


def open_url(value):
    url = str(value or "").strip()
    if not url:
        raise RuntimeError("Configura una URL en el campo Valor.")
    if "://" not in url:
        url = f"https://{url}"
    xdg_open = shutil.which("xdg-open")
    if xdg_open:
        subprocess.Popen(
            [xdg_open, url],
            start_new_session=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return
    webbrowser.open(url)


def open_app(value):
    raw = str(value or "").strip()
    if not raw:
        raise RuntimeError("Configura un comando o aplicación en el campo Valor.")
    parts = [os.path.expanduser(p) for p in shlex.split(raw)]
    if not parts:
        raise RuntimeError("Configura un comando o aplicación en el campo Valor.")
    exe = parts[0]
    if exe == "screenshot" or (exe == "gnome-screenshot" and not shutil.which("gnome-screenshot")):
        trigger_screenshot()
        return
    resolved = shutil.which(exe) or (exe if Path(exe).is_file() else None)
    if not resolved:
        raise RuntimeError(f"No se encontró «{exe}». Comprueba que esté instalada.")
    parts[0] = resolved
    subprocess.Popen(
        parts,
        start_new_session=True,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def run_command(value):
    """Run a shell command or script (.sh) detached via bash -lc."""
    raw = str(value or "").strip()
    if not raw:
        raise RuntimeError("Configura un comando o ruta a script en el campo Valor.")
    expanded = os.path.expanduser(raw)
    script_path = Path(expanded)
    if script_path.is_file() and (script_path.suffix.lower() == ".sh" or not os.access(script_path, os.X_OK)):
        cmd = ["bash", str(script_path)]
    else:
        cmd = ["bash", "-lc", raw]
    subprocess.Popen(
        cmd,
        start_new_session=True,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def type_text(value):
    text = str(value or "")
    if not text:
        raise RuntimeError("Configura un texto en el campo Valor.")
    if _is_wayland():
        try:
            _PORTAL_KB.send_text(text)
            return
        except RuntimeError as portal_err:
            if "cancelado" in str(portal_err).casefold() or "agotado" in str(portal_err).casefold():
                raise
            logging.warning("Portal text injection failed, trying CLI fallback: %s", portal_err)
        wtype = shutil.which("wtype")
        if wtype:
            subprocess.run([wtype, "--", text], check=True, timeout=10)
            return
        ydotool = shutil.which("ydotool")
        if ydotool:
            subprocess.run([ydotool, "type", "--", text], check=True, timeout=10)
            return
    _xdotool("type", "--clearmodifiers", "--", text)


def press_hotkey(value):
    raw = str(value or "").strip()
    if not raw:
        raise RuntimeError("Configura un atajo de teclado en el campo Valor.")
    if _is_wayland() and _gnome_direct_hotkey(raw):
        return
    parsed = parse_hotkey(raw)
    keysyms = [ks for _name, ks in parsed]
    if _is_wayland():
        try:
            _PORTAL_KB.send_hotkey(keysyms)
            return
        except RuntimeError as portal_err:
            if "cancelado" in str(portal_err).casefold() or "agotado" in str(portal_err).casefold():
                raise
            logging.warning("Portal hotkey injection failed, trying CLI fallback: %s", portal_err)
        if shutil.which("xdotool"):
            try:
                _xdotool("key", "--clearmodifiers", raw)
                return
            except Exception:
                pass
        raise RuntimeError("No se pudo enviar el atajo en Wayland. Acepta el permiso de teclado de GNOME o instala wtype/ydotool.")
    _xdotool("key", "--clearmodifiers", raw)


def _run_step(kind, value):
    if kind == "app":
        open_app(value)
    elif kind in ("cmd", "command", "shell"):
        run_command(value)
    elif kind == "url":
        open_url(value)
    elif kind == "text":
        type_text(value)
    elif kind == "hotkey":
        press_hotkey(value)
    elif kind in ("delay", "wait"):
        try:
            ms = int(float(value))
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Pausa no válida: «{value}». Usa milisegundos (ej. delay:500).") from exc
        ms = max(0, min(30000, ms))
        time.sleep(ms / 1000.0)
    else:
        raise ValueError(f"Tipo de paso desconocido: «{kind}». Usa app:, cmd:, url:, hotkey:, text: o delay:.")


def run_sequence(value):
    """Parse steps 'app:...', 'url:...', 'text:...', 'hotkey:...', 'delay:<ms>' and run them."""
    steps = [s.strip() for s in str(value or "").splitlines() if s.strip() and not s.strip().startswith("#")]
    if not steps:
        raise RuntimeError("La secuencia está vacía. Pulsa «Editar pasos…» para añadir acciones.")
    for idx, step in enumerate(steps):
        if ":" not in step:
            raise ValueError(f"Paso no válido: «{step}». Usa app:, url:, hotkey:, text: o delay:.")
        step_kind, _, step_value = step.partition(":")
        _run_step(step_kind.strip().casefold(), step_value.strip())
        if idx < len(steps) - 1:
            time.sleep(0.06)


def _mpris_action(kind):
    method = {"media_play": "PlayPause", "media_next": "Next", "media_prev": "Previous"}[kind]
    Gio, GLib = _get_gio_glib()
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    names_res = bus.call_sync(
        "org.freedesktop.DBus",
        "/org/freedesktop/DBus",
        "org.freedesktop.DBus",
        "ListNames",
        None,
        None,
        Gio.DBusCallFlags.NONE,
        3000,
        None,
    )
    players = [n for n in names_res.unpack()[0] if str(n).startswith("org.mpris.MediaPlayer2.")]
    if not players:
        raise RuntimeError("No hay ningún reproductor multimedia activo.")

    # Prefer a player currently Playing; tolerate AccessDenied peers (e.g. confined snaps).
    ordered = []
    for p in players:
        try:
            st = bus.call_sync(
                p,
                "/org/mpris/MediaPlayer2",
                "org.freedesktop.DBus.Properties",
                "Get",
                GLib.Variant("(ss)", ("org.mpris.MediaPlayer2.Player", "PlaybackStatus")),
                None,
                Gio.DBusCallFlags.NONE,
                1500,
                None,
            ).unpack()[0]
            if st == "Playing":
                ordered.insert(0, p)
            else:
                ordered.append(p)
        except Exception:
            ordered.append(p)

    last_err = None
    for p in ordered:
        try:
            bus.call_sync(
                p,
                "/org/mpris/MediaPlayer2",
                "org.mpris.MediaPlayer2.Player",
                method,
                None,
                None,
                Gio.DBusCallFlags.NONE,
                2000,
                None,
            )
            return
        except Exception as exc:
            last_err = exc
    raise RuntimeError(f"No se pudo controlar el reproductor multimedia ({last_err}).")


def media_action(kind):
    """playerctl -> native MPRIS D-Bus -> X11 xdotool fallback for play/next/prev."""
    if kind not in ("media_play", "media_next", "media_prev"):
        raise ValueError(f"Unknown media action: {kind!r}")
    playerctl = shutil.which("playerctl")
    if playerctl:
        command = {"media_play": "play-pause", "media_next": "next", "media_prev": "previous"}[kind]
        proc = subprocess.run([playerctl, command], timeout=5, capture_output=True, text=True)
        if proc.returncode == 0:
            return
    try:
        _mpris_action(kind)
        return
    except RuntimeError as exc:
        if _is_wayland():
            raise exc
        logging.warning("MPRIS fallback failed on X11: %s", exc)
    _xdotool("key", {"media_play": "XF86AudioPlay", "media_next": "XF86AudioNext", "media_prev": "XF86AudioPrev"}[kind])


def audio_action(kind):
    """PipeWire wpctl (correct syntax) -> pactl -> amixer -> X11 xdotool fallback.

    kind: "volume_up" | "volume_down" | "mute" | "mic_mute".
    """
    wpctl_specs = {
        "volume_up": ("set-volume", "-l", "1.5", "@DEFAULT_AUDIO_SINK@", "5%+"),
        "volume_down": ("set-volume", "@DEFAULT_AUDIO_SINK@", "5%-"),
        "mute": ("set-mute", "@DEFAULT_AUDIO_SINK@", "toggle"),
        "mic_mute": ("set-mute", "@DEFAULT_AUDIO_SOURCE@", "toggle"),
    }
    if kind not in wpctl_specs:
        raise ValueError(f"Unknown audio action: {kind!r}")

    wpctl = shutil.which("wpctl")
    if wpctl:
        subprocess.run([wpctl, *wpctl_specs[kind]], check=True, timeout=5)
        return

    pactl = shutil.which("pactl")
    if pactl:
        pactl_specs = {
            "volume_up": ("set-sink-volume", "@DEFAULT_SINK@", "+5%"),
            "volume_down": ("set-sink-volume", "@DEFAULT_SINK@", "-5%"),
            "mute": ("set-sink-mute", "@DEFAULT_SINK@", "toggle"),
            "mic_mute": ("set-source-mute", "@DEFAULT_SOURCE@", "toggle"),
        }
        subprocess.run([pactl, *pactl_specs[kind]], check=True, timeout=5)
        return

    amixer = shutil.which("amixer")
    if amixer:
        amixer_specs = {
            "volume_up": ("set", "Master", "5%+"),
            "volume_down": ("set", "Master", "5%-"),
            "mute": ("set", "Master", "toggle"),
            "mic_mute": ("set", "Capture", "toggle"),
        }
        subprocess.run([amixer, *amixer_specs[kind]], check=True, timeout=5)
        return

    if _is_wayland():
        raise RuntimeError("No se encontró wpctl, pactl ni amixer para controlar el audio.")
    xf_keys = {
        "volume_up": "XF86AudioRaiseVolume",
        "volume_down": "XF86AudioLowerVolume",
        "mute": "XF86AudioMute",
        "mic_mute": "XF86AudioMicMute",
    }
    _xdotool("key", xf_keys[kind])


def change_brightness(current, delta):
    """Pure clamped calc (0..100). UI owns the settings write + device call."""
    return max(0, min(100, int(current) + int(delta)))


# ---- Updates (GitHub Releases for .deb, fast-forward git pull for source) ----


def get_app_version():
    """Return the installed/source app version string (e.g. '0.5.1')."""
    version_file = APP_ROOT / "VERSION"
    if version_file.is_file():
        text = version_file.read_text(encoding="utf-8").strip()
        if text:
            return text
    pyproject = APP_ROOT / "pyproject.toml"
    if pyproject.is_file():
        match = re.search(r'^\s*version\s*=\s*"([^"]+)"', pyproject.read_text(encoding="utf-8"), re.M)
        if match:
            return match.group(1).strip()
    return APP_VERSION_FALLBACK


def parse_version(text):
    """Parse '0.5.1' or 'mirabox-control-v0.5.1' into a comparable tuple of ints."""
    raw = str(text or "").strip()
    if raw.startswith(RELEASE_TAG_PREFIX):
        raw = raw[len(RELEASE_TAG_PREFIX):]
    raw = raw.lstrip("vV")
    parts = [int(p) for p in re.findall(r"\d+", raw)[:4]]
    return tuple(parts) if parts else (0,)


def _git_repo_root():
    for candidate in (APP_ROOT, APP_ROOT.parent):
        if (candidate / ".git").exists():
            return candidate
    return None


def is_git_checkout():
    """True when running directly from a git clone rather than /opt/mirabox-control."""
    return _git_repo_root() is not None and shutil.which("git") is not None


def _http_get_bytes(url, timeout=15):
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": f"mirabox-control/{get_app_version()}",
            "Accept": "application/vnd.github+json",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def check_for_updates(current_version=None):
    """Check for a newer release (deb mode) or upstream commits (git checkout).

    Returns a dict describing the available update, or None when up-to-date.
    Raises RuntimeError on network/git errors when the caller wants to report them.
    """
    current = current_version or get_app_version()
    repo = _git_repo_root()
    if repo is not None and shutil.which("git"):
        subprocess.run(
            ["git", "-C", str(repo), "fetch", "--quiet"],
            check=True,
            timeout=15,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        proc = subprocess.run(
            ["git", "-C", str(repo), "rev-list", "--count", "HEAD..@{u}"],
            check=True,
            timeout=10,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
        )
        behind = int((proc.stdout or "0").strip() or 0)
        if behind > 0:
            logging.info("Update check (git): %s new commit(s) available", behind)
            return {
                "mode": "git",
                "commits": behind,
                "current": current,
                "latest": f"+{behind} commit{'s' if behind != 1 else ''}",
                "url": f"https://github.com/{GITHUB_REPO}",
            }
        logging.info("Update check (git): up to date")
        return None

    try:
        releases = json.loads(_http_get_bytes(RELEASES_API_URL, timeout=12).decode("utf-8"))
    except Exception as exc:
        logging.warning("Update check (releases) failed: %s", exc)
        raise
    if not isinstance(releases, list):
        raise RuntimeError("Respuesta inesperada de GitHub Releases.")
    best = None
    best_tuple = parse_version(current)
    for rel in releases:
        if not isinstance(rel, dict) or rel.get("draft") or rel.get("prerelease"):
            continue
        tag = str(rel.get("tag_name") or "")
        if not tag.startswith(RELEASE_TAG_PREFIX):
            continue
        ver_str = tag[len(RELEASE_TAG_PREFIX):]
        ver_tuple = parse_version(ver_str)
        if ver_tuple <= best_tuple:
            continue
        assets = rel.get("assets") or []
        expected_deb = f"mirabox-control_{ver_str}_amd64.deb"
        deb_asset = next((a for a in assets if a.get("name") == expected_deb), None)
        sums_asset = next((a for a in assets if a.get("name") == "SHA256SUMS.txt"), None)
        if not deb_asset or not sums_asset:
            continue
        best_tuple = ver_tuple
        best = {
            "mode": "deb",
            "version": ver_str,
            "tag": tag,
            "current": current,
            "latest": f"v{ver_str}",
            "url": str(rel.get("html_url") or RELEASES_URL),
            "deb_name": expected_deb,
            "deb_url": str(deb_asset.get("browser_download_url") or ""),
            "sums_url": str(sums_asset.get("browser_download_url") or ""),
        }
    if best is not None:
        logging.info("Update check (releases): new version %s available (current %s)", best["version"], current)
    else:
        logging.info("Update check (releases): up to date (current %s)", current)
    return best


def verify_sha256(file_path, sums_text, asset_name):
    """Verify file SHA-256 against SHA256SUMS.txt. Raises ValueError on mismatch."""
    expected = None
    for line in sums_text.splitlines():
        parts = line.strip().split()
        if len(parts) >= 2 and Path(parts[-1].lstrip("*")).name == asset_name:
            expected = parts[0].lower()
            break
    if not expected or not re.fullmatch(r"[0-9a-f]{64}", expected):
        raise ValueError(f"SHA256SUMS.txt no contiene una firma válida para {asset_name}.")
    digest = hashlib.sha256()
    with open(file_path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    actual = digest.hexdigest().lower()
    if not hmac.compare_digest(actual, expected):
        raise ValueError("La verificación SHA-256 falló. Se canceló la instalación por seguridad.")
    return True


def install_update(update_info, progress_cb=None):
    """Install a verified .deb release (via pkexec apt-get) or fast-forward git repo."""
    if update_info.get("mode") == "git":
        repo = _git_repo_root()
        if repo is None:
            raise RuntimeError("No se encontró el repositorio Git.")
        if progress_cb:
            progress_cb("Ejecutando git pull --ff-only…")
        proc = subprocess.run(
            ["git", "-C", str(repo), "pull", "--ff-only"],
            timeout=60,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout or "").strip()
            raise RuntimeError(f"No se pudo actualizar con git pull: {err or 'error desconocido'}")
        return True

    deb_url = update_info.get("deb_url", "")
    sums_url = update_info.get("sums_url", "")
    deb_name = update_info.get("deb_name", "")
    if not deb_url.startswith(DOWNLOAD_URL_PREFIX) or not sums_url.startswith(DOWNLOAD_URL_PREFIX):
        raise ValueError("URL de descarga no permitida.")
    pkexec = shutil.which("pkexec")
    apt_get = shutil.which("apt-get")
    if not pkexec or not apt_get:
        raise RuntimeError("No se encontró pkexec/apt-get. Descarga e instala el .deb desde GitHub Releases.")

    with tempfile.TemporaryDirectory(prefix="mirabox-update-") as tmp:
        tmp_dir = Path(tmp)
        deb_path = tmp_dir / deb_name
        if progress_cb:
            progress_cb(f"Descargando {deb_name}…")
        sums_text = _http_get_bytes(sums_url, timeout=20).decode("utf-8")
        deb_bytes = _http_get_bytes(deb_url, timeout=120)
        deb_path.write_bytes(deb_bytes)
        if progress_cb:
            progress_cb("Verificando firma SHA-256…")
        verify_sha256(deb_path, sums_text, deb_name)
        if progress_cb:
            progress_cb("Esperando confirmación para instalar…")
        proc = subprocess.run(
            [pkexec, apt_get, "install", "-y", str(deb_path)],
            timeout=300,
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            if proc.returncode in (126, 127):
                raise RuntimeError("Instalación cancelada por el usuario.")
            err = (proc.stderr or proc.stdout or "").strip()
            raise RuntimeError(f"No se pudo instalar la actualización: {err or f'código {proc.returncode}'}")
    return True


# ----------------------------------------------------------------------
# Scene import / export (Linux JSON & StreamDock Windows/macOS .SDProfile)
# ----------------------------------------------------------------------
IMPORTED_ICONS_DIR = CONFIG_DIR / "imported_icons"
SD_MULTIMEDIA_TO_KIND = {
    0: ("media_play", "Play / Pause"),
    1: ("media_play", "Stop / Pause"),
    2: ("media_prev", "Anterior"),
    3: ("media_next", "Siguiente"),
    4: ("mute", "Silenciar"),
    5: ("volume_up", "Volumen +"),
    6: ("volume_down", "Volumen -"),
}
KIND_TO_SD_MULTIMEDIA = {
    "media_play": 0,
    "media_prev": 2,
    "media_next": 3,
    "mute": 4,
    "volume_up": 5,
    "volume_down": 6,
}
_WIN_APP_ALIASES = {
    "spotify": ("app", "spotify"),
    "discord": ("app", "discord"),
    "brave": ("app", "brave-browser"),
    "google chrome": ("app", "google-chrome"),
    "chrome": ("app", "google-chrome"),
    "microsoft edge": ("app", "microsoft-edge"),
    "msedge": ("app", "microsoft-edge"),
    "firefox": ("app", "firefox"),
    "mozilla firefox": ("app", "firefox"),
    "steam": ("app", "steam"),
    "visual studio code": ("app", "code"),
    "vscode": ("app", "code"),
    "code": ("app", "code"),
    "obs studio": ("app", "obs"),
    "obs": ("app", "obs"),
    "obs64": ("app", "obs"),
    "gimp": ("app", "gimp"),
    "inkscape": ("app", "inkscape"),
    "vlc": ("app", "vlc"),
    "telegram": ("app", "telegram-desktop"),
    "slack": ("app", "slack"),
    "zoom": ("app", "zoom"),
    "whatsapp": ("url", "https://web.whatsapp.com"),
    "antigravity": ("app", "antigravity"),
    "notepad++": ("app", "gnome-text-editor"),
    "terminal": ("app", "gnome-terminal"),
    "windows terminal": ("app", "gnome-terminal"),
    "powershell": ("app", "gnome-terminal"),
    "cmd": ("app", "gnome-terminal"),
}
_WIN_PROC_TO_LINUX = {
    "brave": "brave-browser",
    "msedge": "microsoft-edge",
    "chrome": "google-chrome",
    "obs64": "obs",
    "obs32": "obs",
    "code": "code",
    "spotify": "spotify",
    "discord": "discord",
    "steam": "steam",
    "firefox": "firefox",
    "antigravity": "antigravity",
    "telegram": "telegram-desktop",
    "slack": "slack",
    "zoom": "zoom",
}
_VK_TO_KEYSYM = {
    8: "BackSpace",
    9: "Tab",
    13: "Return",
    19: "Pause",
    20: "Caps_Lock",
    27: "Escape",
    32: "space",
    33: "Prior",
    34: "Next",
    35: "End",
    36: "Home",
    37: "Left",
    38: "Up",
    39: "Right",
    40: "Down",
    44: "Print",
    45: "Insert",
    46: "Delete",
    186: "semicolon",
    187: "equal",
    188: "comma",
    189: "minus",
    190: "period",
    191: "slash",
    192: "grave",
    219: "bracketleft",
    220: "backslash",
    221: "bracketright",
    222: "apostrophe",
}
for _c in range(ord("A"), ord("Z") + 1):
    _VK_TO_KEYSYM[_c] = chr(_c).lower()
for _d in range(ord("0"), ord("9") + 1):
    _VK_TO_KEYSYM[_d] = chr(_d)
for _n in range(10):
    _VK_TO_KEYSYM[96 + _n] = f"KP_{_n}"
for _f in range(1, 25):
    _VK_TO_KEYSYM[111 + _f] = f"F{_f}"
_KEYSYM_TO_VK = {v.lower(): k for k, v in _VK_TO_KEYSYM.items()}
_KEYSYM_TO_VK.update({"enter": 13, "return": 13, "esc": 27, "pgup": 33, "pgdn": 34, "del": 46, "bs": 8})

_MAX_SINGLE_ICON_BYTES = 8 * 1024 * 1024
_MAX_TOTAL_ICON_BYTES = 100 * 1024 * 1024


def _safe_slug(name):
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", str(name or "scene")).strip("_").lower()
    return slug[:40] or "scene"


def _unique_scene_name(base, existing):
    name = str(base or "").strip() or "Escena importada"
    if name not in existing:
        return name
    n = 2
    while f"{name} ({n})" in existing:
        n += 1
    return f"{name} ({n})"


def _normalize_win_app_identifier(raw):
    text = str(raw or "").strip()
    if not text or text.casefold() in ("ninguno", "none", "null"):
        return ""
    base = ntpath.basename(text.replace("\\", "/")).strip()
    stem = re.sub(r"\.exe$", "", base, flags=re.IGNORECASE).strip().lower()
    if not stem or stem in ("ninguno", "none"):
        return ""
    return _WIN_PROC_TO_LINUX.get(stem, stem)


def _sd_hotkey_to_linux(hk):
    if not isinstance(hk, dict):
        return ""
    vk = hk.get("VKeyCode", -1)
    if not isinstance(vk, int) or vk <= 0:
        return ""
    key = _VK_TO_KEYSYM.get(vk, "")
    if not key:
        return ""
    parts = []
    if hk.get("KeyCtrl"):
        parts.append("ctrl")
    if hk.get("KeyCmd"):
        parts.append("Super")
    if hk.get("KeyOption"):
        parts.append("alt")
    if hk.get("KeyShift"):
        parts.append("shift")
    parts.append(key)
    return "+".join(parts)


def _linux_hotkey_to_sd(combo):
    raw = str(combo or "").strip()
    if not raw:
        return None
    ctrl = shift = alt = cmd = False
    vk = -1
    for token in [t.strip() for t in raw.split("+") if t.strip()]:
        low = token.lower()
        if low in ("ctrl", "control", "primary"):
            ctrl = True
        elif low in ("shift",):
            shift = True
        elif low in ("alt", "option"):
            alt = True
        elif low in ("super", "meta", "win", "cmd", "command"):
            cmd = True
        elif low in _KEYSYM_TO_VK:
            vk = _KEYSYM_TO_VK[low]
    if vk <= 0:
        return None
    return {
        "KeyCmd": cmd,
        "KeyCtrl": ctrl,
        "KeyModifiers": 65536,
        "KeyOption": alt,
        "KeyShift": shift,
        "NativeCode": -1,
        "QTKeyCode": -1,
        "VKeyCode": vk,
    }


def _resolve_win_app_name(name):
    raw = str(name or "").strip()
    if not raw:
        return None
    low = re.sub(r"\s*-\s*acceso directo$", "", raw, flags=re.IGNORECASE).strip().lower()
    if low in _WIN_APP_ALIASES:
        return _WIN_APP_ALIASES[low]
    for alias, target in _WIN_APP_ALIASES.items():
        if alias in low:
            return target
    return None


def _extract_sd_icon(zf, rel_path, prefix, dest_dir, cache, budget):
    rel = str(rel_path or "").replace("\\", "/").strip().lstrip("/")
    if not rel or ".." in rel.split("/"):
        return ""
    candidates = [
        f"{prefix}{rel}" if prefix else rel,
        f"{prefix}Images/{rel}" if prefix else f"Images/{rel}",
        f"Images/{rel}",
        rel,
    ]
    all_names = zf.namelist()
    all_names_set = set(all_names)
    low_map = {n.lower(): n for n in all_names}
    chosen = None
    for cand in candidates:
        if cand in all_names_set:
            chosen = cand
            break
        if cand.lower() in low_map:
            chosen = low_map[cand.lower()]
            break
    if chosen is None:
        return ""
    if chosen in cache:
        return cache[chosen]
    info = zf.getinfo(chosen)
    if info.file_size <= 0 or info.file_size > _MAX_SINGLE_ICON_BYTES:
        return ""
    if budget[0] + info.file_size > _MAX_TOTAL_ICON_BYTES:
        return ""
    ext = Path(chosen).suffix.lower()
    if ext not in (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"):
        return ""
    data = zf.read(chosen)
    budget[0] += len(data)
    digest = hashlib.sha256(data).hexdigest()[:16]
    dest_dir.mkdir(parents=True, exist_ok=True)
    target = (dest_dir / f"{digest}{ext}").resolve()
    if dest_dir.resolve() not in target.parents:
        return ""
    if not target.exists():
        target.write_bytes(data)
    cache[chosen] = str(target)
    return str(target)


def _clean_title(title, fallback=""):
    txt = str(title or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    txt = re.sub(r"\s*\n\s*", " ", txt).strip()
    return txt or fallback


def _convert_sd_open_path(raw_path):
    p = str(raw_path or "").strip()
    if not p:
        return None, ""
    if re.match(r"^(https?|mailto)://", p, re.IGNORECASE) or p.lower().startswith("mailto:"):
        return "url", p
    base = ntpath.basename(p.replace("\\", "/")).lower()
    if base.endswith((".bat", ".cmd", ".ps1")):
        if any(tok in base for tok in ("poweroff", "shutdown", "apagar")):
            return "command", "systemctl poweroff"
        if any(tok in base for tok in ("reboot", "restart", "reiniciar")):
            return "command", "systemctl reboot"
        return None, f"Script Windows ({base})"
    if base.endswith((".exe", ".lnk", ".moba", ".msi")):
        return None, f"Archivo Windows ({base})"
    if p.startswith("/") or base.endswith(".sh"):
        return "command", p
    return None, base


def _convert_sd_action(act, key_num, zf, prefix, dest_dir, cache, budget, stats, parent_name, folder_loader):
    item = key_default(key_num)
    uuid_str = str(act.get("UUID") or "").strip()
    states = act.get("States") or []
    st0 = states[0] if states and isinstance(states[0], dict) else {}
    settings = act.get("Settings") if isinstance(act.get("Settings"), dict) else {}
    raw_title = _clean_title(st0.get("Title", ""))
    icon_path = _extract_sd_icon(zf, st0.get("Image", ""), prefix, dest_dir, cache, budget)
    if icon_path:
        stats["icons_extracted"] += 1

    kind = "none"
    value = ""
    default_label = f"Tecla {key_num}"

    if uuid_str == "com.hotspot.streamdock.system.multimedia":
        idx = settings.get("actionIdx", 0)
        try:
            idx = int(idx)
        except (TypeError, ValueError):
            idx = 0
        kind, default_label = SD_MULTIMEDIA_TO_KIND.get(idx, ("media_play", "Multimedia"))
    elif uuid_str == "com.hotspot.streamdock.device.brightness":
        idx = settings.get("actionIdx", 0)
        if str(idx) == "1":
            kind, default_label = "brightness_down", "Brillo -"
        else:
            kind, default_label = "brightness_up", "Brillo +"
    elif uuid_str == "com.hotspot.streamdock.page.next":
        kind, default_label = "page_next", "Siguiente"
    elif uuid_str == "com.hotspot.streamdock.page.previous":
        kind, default_label = "page_prev", "Anterior"
    elif uuid_str == "com.hotspot.streamdock.profile.backtoparent":
        kind, value, default_label = "back_scene", "", "Volver"
    elif uuid_str == "com.hotspot.streamdock.profile.rotate":
        target_uuid = str(settings.get("ProfileUUID") or "").strip()
        if target_uuid == "PreviousScene":
            kind, value, default_label = "back_scene", "", "Escena anterior"
        else:
            kind, value, default_label = "scene", "", "Cambiar escena"
    elif uuid_str == "com.hotspot.streamdock.profile.openchild":
        child_uuid = str(settings.get("ProfileUUID") or "").strip()
        folder_name = raw_title or "Carpeta"
        if child_uuid:
            created = folder_loader(child_uuid, folder_name, parent_name)
            if created:
                kind, value, default_label = "folder", created, created
            else:
                stats["warnings"].append(f"Carpeta no encontrada en perfil: {folder_name}")
        else:
            stats["warnings"].append(f"Carpeta sin destino: {folder_name}")
    elif uuid_str == "com.hotspot.streamdock.system.website":
        url = str(settings.get("path") or settings.get("url") or "").strip()
        if url:
            kind, value = "url", url
            host = re.sub(r"^https?://(www\.)?", "", url, flags=re.IGNORECASE).split("/")[0]
            default_label = host or "Web"
    elif uuid_str == "com.hotspot.streamdock.system.text":
        text = str(settings.get("pastedText") or "")
        if text:
            kind, value = "text", text
            first_line = text.strip().splitlines()[0][:18] if text.strip() else "Texto"
            default_label = first_line
    elif uuid_str == "com.hotspot.streamdock.system.hotkey":
        hotkeys = settings.get("Hotkeys") or []
        combo = _sd_hotkey_to_linux(hotkeys[0]) if hotkeys else ""
        if combo:
            kind, value, default_label = "hotkey", combo, combo
        else:
            stats["warnings"].append(f"Atajo no reconocido en tecla {key_num}")
    elif uuid_str == "com.hotspot.streamdock.system.openApps":
        apps = settings.get("applications") or []
        aid = settings.get("appId")
        app_name = ""
        if isinstance(aid, str) and aid.isdigit():
            aid = int(aid)
        if isinstance(aid, int) and isinstance(apps, list) and 0 <= aid < len(apps) and isinstance(apps[aid], dict):
            app_name = str(apps[aid].get("name") or "").strip()
        clean_app = re.sub(r"\s*-\s*acceso directo$", "", app_name, flags=re.IGNORECASE).strip()
        mapped = _resolve_win_app_name(app_name)
        if mapped:
            kind, value = mapped
            default_label = clean_app or value
        else:
            default_label = clean_app or "App Windows"
            if clean_app:
                stats["warnings"].append(f"App de Windows sin equivalente directo: {clean_app}")
    elif uuid_str == "com.hotspot.streamdock.system.open":
        raw_path = str(settings.get("path") or "").strip()
        mapped_kind, mapped_val = _convert_sd_open_path(raw_path)
        if mapped_kind:
            kind, value = mapped_kind, mapped_val
            default_label = mapped_val if mapped_kind == "url" else (
                "Apagar" if "poweroff" in mapped_val else ("Reiniciar" if "reboot" in mapped_val else ntpath.basename(mapped_val))
            )
        elif mapped_val:
            default_label = ntpath.basename(raw_path.replace("\\", "/")) or "Abrir"
            stats["warnings"].append(mapped_val)
    elif uuid_str == "com.hotspot.streamdock.multiactions.routine":
        raw_subs = act.get("Actions") or []
        sub_list = []
        for entry in raw_subs:
            if isinstance(entry, dict) and isinstance(entry.get("Actions"), list):
                sub_list.extend(entry["Actions"])
            elif isinstance(entry, dict):
                sub_list.append(entry)
        steps = []
        for sub in sub_list:
            su = str(sub.get("UUID") or "")
            ss = sub.get("Settings") if isinstance(sub.get("Settings"), dict) else {}
            if su == "com.hotspot.streamdock.system.hotkey":
                hks = ss.get("Hotkeys") or []
                c = _sd_hotkey_to_linux(hks[0]) if hks else ""
                if c:
                    steps.append(f"hotkey:{c}")
            elif su == "com.hotspot.streamdock.system.text":
                tx = str(ss.get("pastedText") or "").strip()
                if tx:
                    steps.append(f"text:{tx}")
            elif su == "com.hotspot.streamdock.system.website":
                u = str(ss.get("path") or ss.get("url") or "").strip()
                if u:
                    steps.append(f"url:{u}")
            elif su == "com.hotspot.streamdock.system.openApps":
                apps = ss.get("applications") or []
                aid = ss.get("appId")
                if isinstance(aid, str) and aid.isdigit():
                    aid = int(aid)
                if isinstance(aid, int) and isinstance(apps, list) and 0 <= aid < len(apps) and isinstance(apps[aid], dict):
                    m = _resolve_win_app_name(apps[aid].get("name", ""))
                    if m:
                        steps.append(f"{m[0]}:{m[1]}")
            elif su == "com.hotspot.streamdock.system.open":
                mk, mv = _convert_sd_open_path(ss.get("path", ""))
                if mk:
                    steps.append(f"{'cmd' if mk == 'command' else mk}:{mv}")
            elif su == "com.hotspot.streamdock.multiactions.delay":
                try:
                    ms = int(float(ss.get("delay", 200)))
                    steps.append(f"delay:{max(0, min(30000, ms))}")
                except (TypeError, ValueError):
                    pass
        if steps:
            kind, value, default_label = "sequence", "\n".join(steps), "Secuencia"
        else:
            default_label = "Rutina Windows"
            stats["warnings"].append(f"Rutina de Windows sin pasos compatibles en tecla {key_num}")
    elif uuid_str == "com.barraider.wintools.audiomute":
        kind, default_label = "mute", "Silenciar audio"
    elif uuid_str == "com.hotspot.streamdock.discord.mute":
        kind, default_label = "mic_mute", "Silenciar mic"
    else:
        short = uuid_str.split(".")[-1] if uuid_str else "desconocida"
        default_label = raw_title or short
        if uuid_str:
            stats["warnings"].append(f"Plugin externo no soportado: {short}")

    item["kind"] = kind
    item["value"] = value
    item["label"] = raw_title or default_label
    item["icon"] = icon_path or get_default_icon_for_kind(kind)
    return item


def import_sdprofile(path, existing_scenes=None, icon_dir=None):
    """Import a Windows/macOS StreamDock .SDProfile ZIP into MiraBox Control scenes."""
    existing = set(existing_scenes.keys()) if isinstance(existing_scenes, dict) else set(existing_scenes or ())
    src = Path(path)
    if not zipfile.is_zipfile(src):
        raise ValueError("El archivo .SDProfile no es un archivo ZIP válido.")

    stats = {"pages": 0, "keys_imported": 0, "folders": 0, "icons_extracted": 0, "warnings": []}
    imported = {}
    icon_cache = {}
    budget = [0]

    with zipfile.ZipFile(src) as zf:
        names = set(zf.namelist())
        if "manifest.json" not in names:
            raise ValueError("El archivo .SDProfile no contiene manifest.json.")
        root_manifest = json.loads(zf.read("manifest.json").decode("utf-8", errors="replace"))
        base_name = str(root_manifest.get("Name") or src.stem).strip() or src.stem
        primary_name = _unique_scene_name(base_name, existing)
        existing.add(primary_name)

        dest_base = Path(icon_dir) if icon_dir else IMPORTED_ICONS_DIR
        slug = f"{_safe_slug(primary_name)}-{hashlib.sha256(primary_name.encode('utf-8')).hexdigest()[:6]}"
        dest_dir = dest_base / slug

        visited_folders = set()

        def load_manifest_dict(entry):
            if entry not in names:
                return None
            return json.loads(zf.read(entry).decode("utf-8", errors="replace"))

        def convert_page(manifest, prefix, page_name, parent_name):
            keys = {str(i): key_default(i) for i in range(1, KEYS + 1)}
            actions = manifest.get("Actions") or {}
            for pos, act in actions.items():
                if not isinstance(act, dict):
                    continue
                if act.get("Controller") == "Information":
                    continue
                parts = str(pos).split(",")
                if len(parts) != 2:
                    continue
                try:
                    col, row = int(parts[0]), int(parts[1])
                except ValueError:
                    continue
                if not (0 <= col < 5 and 0 <= row < 3):
                    continue
                key_num = row * 5 + col + 1
                keys[str(key_num)] = _convert_sd_action(
                    act, key_num, zf, prefix, dest_dir, icon_cache, budget, stats,
                    parent_name, load_folder,
                )
                stats["keys_imported"] += 1
            return {"name": page_name, "keys": keys}

        def load_folder(child_uuid, folder_label, parent_name):
            norm_uuid = child_uuid if child_uuid.endswith(".sdProfile") else f"{child_uuid}.sdProfile"
            if norm_uuid in visited_folders:
                return ""
            manifest_entry = f"profiles/{norm_uuid}/manifest.json"
            child_manifest = load_manifest_dict(manifest_entry)
            if child_manifest is None:
                return ""
            visited_folders.add(norm_uuid)
            fname = _unique_scene_name(folder_label or child_manifest.get("Name") or "Carpeta", existing)
            existing.add(fname)
            child_pages = []
            c_pages = (child_manifest.get("Pages") or {}).get("Pages") or []
            if len(c_pages) > 1:
                for idx, pu in enumerate(c_pages):
                    p_norm = pu if pu.endswith(".sdProfile") else f"{pu}.sdProfile"
                    p_entry = f"profiles/{p_norm}/manifest.json"
                    pm = load_manifest_dict(p_entry)
                    if pm is not None:
                        child_pages.append(convert_page(pm, f"profiles/{p_norm}/", f"Página {idx + 1}", fname))
                    else:
                        child_pages.append(convert_page(child_manifest, f"profiles/{norm_uuid}/", f"Página {idx + 1}", fname))
            else:
                child_pages.append(convert_page(child_manifest, f"profiles/{norm_uuid}/", "Página 1", fname))
            imported[fname] = {
                "name": fname,
                "linked_app": "",
                "parent": parent_name,
                "pages": child_pages or [{"name": "Página 1", "keys": {str(i): key_default(i) for i in range(1, KEYS + 1)}}],
                "page": 0,
            }
            stats["folders"] += 1
            return fname

        page_uuids = (root_manifest.get("Pages") or {}).get("Pages") or []
        pages = []
        root_used = False
        if page_uuids:
            for idx, pu in enumerate(page_uuids):
                p_norm = pu if pu.endswith(".sdProfile") else f"{pu}.sdProfile"
                p_entry = f"profiles/{p_norm}/manifest.json"
                pm = load_manifest_dict(p_entry)
                if pm is not None:
                    pages.append(convert_page(pm, f"profiles/{p_norm}/", f"Página {idx + 1}", primary_name))
                elif not root_used:
                    root_used = True
                    pages.append(convert_page(root_manifest, "", f"Página {idx + 1}", primary_name))
        if not pages:
            pages.append(convert_page(root_manifest, "", "Página 1", primary_name))

        stats["pages"] = len(pages)
        linked = _normalize_win_app_identifier(root_manifest.get("AppIdentifier", ""))
        primary_scene = {
            "name": primary_name,
            "linked_app": linked,
            "pages": pages,
            "page": 0,
        }
        ordered = {primary_name: primary_scene}
        ordered.update(imported)
    return primary_name, ordered, stats


def import_scene_file(path, existing_scenes=None, icon_dir=None):
    """Auto-detect and import a MiraBox JSON scene or StreamDock .SDProfile."""
    src = Path(path)
    low = src.suffix.lower()
    if low in (".sdprofile", ".streamdeckprofile") or zipfile.is_zipfile(src):
        return import_sdprofile(src, existing_scenes=existing_scenes, icon_dir=icon_dir)

    raw = json.loads(src.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("El archivo JSON no contiene una escena válida.")
    existing = set(existing_scenes.keys()) if isinstance(existing_scenes, dict) else set(existing_scenes or ())

    if raw.get("format") == "mirabox-control-scene" and isinstance(raw.get("scene"), dict):
        scene_raw = raw["scene"]
        children_raw = raw.get("children") if isinstance(raw.get("children"), dict) else {}
    else:
        scene_raw = raw
        children_raw = raw.get("children") if isinstance(raw.get("children"), dict) else {}

    base_name = str(scene_raw.get("name") or src.stem).strip() or src.stem
    primary_name = _unique_scene_name(base_name, existing)
    existing.add(primary_name)

    norm_map = {primary_name: dict(scene_raw, name=primary_name)}
    rename_map = {base_name: primary_name}
    for cname, cdata in children_raw.items():
        if not isinstance(cdata, dict):
            continue
        new_cname = _unique_scene_name(cdata.get("name") or cname, existing)
        existing.add(new_cname)
        rename_map[cname] = new_cname
        norm_map[new_cname] = dict(cdata, name=new_cname)

    normalized = normalize({"selected_scene": primary_name, "scenes": norm_map})["scenes"]
    for sc in normalized.values():
        if sc.get("parent") in rename_map:
            sc["parent"] = rename_map[sc["parent"]]
        for page in sc.get("pages", []):
            for item in page.get("keys", {}).values():
                if item.get("kind") in ("folder", "scene") and item.get("value") in rename_map:
                    item["value"] = rename_map[item["value"]]

    keys_count = sum(
        1 for sc in normalized.values()
        for pg in sc.get("pages", [])
        for it in pg.get("keys", {}).values()
        if it.get("kind") != "none"
    )
    stats = {
        "pages": len(normalized[primary_name].get("pages", [])),
        "keys_imported": keys_count,
        "folders": max(0, len(normalized) - 1),
        "icons_extracted": 0,
        "warnings": [],
    }
    return primary_name, normalized, stats


def _collect_scene_children(scene_name, all_scenes, visited=None):
    if visited is None:
        visited = set()
    children = {}
    if not isinstance(all_scenes, dict):
        return children
    for cname, cdata in all_scenes.items():
        if cname in visited or cname == scene_name:
            continue
        if isinstance(cdata, dict) and cdata.get("parent") == scene_name:
            visited.add(cname)
            children[cname] = cdata
            children.update(_collect_scene_children(cname, all_scenes, visited))
    return children


def _embed_icon_to_sd(zf, icon_path, prefix, icon_cache):
    raw = str(icon_path or "").strip()
    if not raw:
        return ""
    p = Path(raw)
    if not p.is_file():
        return ""
    cache_key = (prefix, str(p))
    if cache_key in icon_cache:
        return icon_cache[cache_key]
    data = p.read_bytes()
    ext = p.suffix.lower() or ".png"
    digest = hashlib.sha256(data).hexdigest()[:24].upper()
    rel = f"Images/{digest}{ext}"
    zf.writestr(f"{prefix}{rel}" if prefix else rel, data)
    icon_cache[cache_key] = rel
    return rel


def _page_to_sd_actions(page, zf, prefix, folder_uuid_map, icon_cache):
    actions = {}
    for k_str, item in (page.get("keys") or {}).items():
        if not isinstance(item, dict):
            continue
        try:
            k_num = int(k_str)
        except ValueError:
            continue
        if not (1 <= k_num <= KEYS):
            continue
        kind = item.get("kind", "none")
        val = str(item.get("value") or "")
        label = str(item.get("label") or "")
        icon_rel = _embed_icon_to_sd(zf, item.get("icon", ""), prefix, icon_cache)
        if kind == "none" and not icon_rel:
            continue

        col = (k_num - 1) % 5
        row = (k_num - 1) // 5
        uuid_str = ""
        settings = {}
        state = {"Image": icon_rel, "Title": label}
        sub_actions = None

        if kind in KIND_TO_SD_MULTIMEDIA:
            uuid_str = "com.hotspot.streamdock.system.multimedia"
            settings = {"actionIdx": KIND_TO_SD_MULTIMEDIA[kind]}
        elif kind == "brightness_up":
            uuid_str = "com.hotspot.streamdock.device.brightness"
            settings = {"actionIdx": 0}
        elif kind == "brightness_down":
            uuid_str = "com.hotspot.streamdock.device.brightness"
            settings = {"actionIdx": 1}
        elif kind == "page_next":
            uuid_str = "com.hotspot.streamdock.page.next"
        elif kind == "page_prev":
            uuid_str = "com.hotspot.streamdock.page.previous"
        elif kind == "back_scene":
            uuid_str = "com.hotspot.streamdock.profile.backtoparent"
        elif kind == "folder" and val in folder_uuid_map:
            uuid_str = "com.hotspot.streamdock.profile.openchild"
            settings = {"ProfileUUID": folder_uuid_map[val]}
        elif kind == "scene":
            uuid_str = "com.hotspot.streamdock.profile.rotate"
            settings = {"DeviceUUID": "", "ProfileUUID": folder_uuid_map.get(val, "")}
        elif kind == "url":
            uuid_str = "com.hotspot.streamdock.system.website"
            settings = {"openInBrowser": True, "path": val}
        elif kind == "text":
            uuid_str = "com.hotspot.streamdock.system.text"
            settings = {"isSendingEnter": False, "pastedText": val, "useCopyAndPaste": True}
        elif kind == "hotkey":
            hk = _linux_hotkey_to_sd(val)
            if hk:
                uuid_str = "com.hotspot.streamdock.system.hotkey"
                settings = {"Coalesce": True, "Hotkeys": [hk], "hotkeyRadioButtonIndex": 0}
        elif kind in ("app", "command"):
            uuid_str = "com.hotspot.streamdock.system.open"
            settings = {"path": val}
        elif kind == "sequence":
            uuid_str = "com.hotspot.streamdock.multiactions.routine"
            settings = {"cycleDelay": 100, "cycleMode": 0, "cycleNumber": 1, "enablingCycle": False}
            steps = []
            for line in val.splitlines():
                line = line.strip()
                if not line or ":" not in line:
                    continue
                sk, _, sv = line.partition(":")
                sk, sv = sk.strip().lower(), sv.strip()
                if sk == "hotkey":
                    hk = _linux_hotkey_to_sd(sv)
                    if hk:
                        steps.append({"UUID": "com.hotspot.streamdock.system.hotkey", "Settings": {"Hotkeys": [hk]}})
                elif sk == "text":
                    steps.append({"UUID": "com.hotspot.streamdock.system.text", "Settings": {"pastedText": sv}})
                elif sk == "url":
                    steps.append({"UUID": "com.hotspot.streamdock.system.website", "Settings": {"path": sv}})
                elif sk in ("app", "cmd", "command"):
                    steps.append({"UUID": "com.hotspot.streamdock.system.open", "Settings": {"path": sv}})
                elif sk in ("delay", "wait") and sv.isdigit():
                    steps.append({"UUID": "com.hotspot.streamdock.multiactions.delay", "Settings": {"delay": int(sv)}})
            sub_actions = [{"Actions": steps}]

        if not uuid_str:
            continue
        act_obj = {
            "Controller": "Keypad",
            "Settings": settings,
            "State": 0,
            "States": [state],
            "UUID": uuid_str,
        }
        if sub_actions is not None:
            act_obj["Actions"] = sub_actions
        actions[f"{col},{row}"] = act_obj
    return actions


def export_scene(scene, path, all_scenes=None):
    """Export a scene (and its child folders) to MiraBox JSON or StreamDock .SDProfile."""
    dest = Path(path)
    scene_name = str(scene.get("name") or dest.stem).strip() or "escena"
    children = _collect_scene_children(scene_name, all_scenes)
    ext = dest.suffix.lower()

    if ext in (".sdprofile", ".streamdeckprofile"):
        folder_uuid_map = {cname: f"{uuid.uuid4().hex.upper()}.sdProfile" for cname in children}
        icon_cache = {}
        pages = scene.get("pages") or [{"name": "Página 1", "keys": {}}]
        page_uuids = [f"{uuid.uuid4().hex.upper()}.sdProfile" for _ in pages]

        with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for idx in range(1, len(pages)):
                p_uuid = page_uuids[idx]
                p_prefix = f"profiles/{p_uuid}/"
                p_actions = _page_to_sd_actions(pages[idx], zf, p_prefix, folder_uuid_map, icon_cache)
                zf.writestr(f"{p_prefix}manifest.json", json.dumps({
                    "Actions": p_actions,
                    "Name": pages[idx].get("name", f"Página {idx + 1}"),
                    "Version": "1.0",
                }, ensure_ascii=False, indent=2))

            for cname, cdata in children.items():
                f_uuid = folder_uuid_map[cname]
                f_prefix = f"profiles/{f_uuid}/"
                c_pages = cdata.get("pages") or [{"name": "Página 1", "keys": {}}]
                c_actions = _page_to_sd_actions(c_pages[0], zf, f_prefix, folder_uuid_map, icon_cache)
                zf.writestr(f"{f_prefix}manifest.json", json.dumps({
                    "Actions": c_actions,
                    "Name": cname,
                    "Version": "1.0",
                }, ensure_ascii=False, indent=2))

            root_actions = _page_to_sd_actions(pages[0], zf, "", folder_uuid_map, icon_cache)
            root_manifest = {
                "Actions": root_actions,
                "AppIdentifier": scene.get("linked_app", "") or "",
                "DeviceModel": "20GBA9901",
                "Name": scene_name,
                "Pages": {"Current": page_uuids[0], "Pages": page_uuids},
                "Version": "1.0",
            }
            zf.writestr("manifest.json", json.dumps(root_manifest, ensure_ascii=False, indent=2))
        return "sdprofile"

    payload = {
        "format": "mirabox-control-scene",
        "version": 1,
        "scene": scene,
    }
    if children:
        payload["children"] = children
    dest.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return "json"
