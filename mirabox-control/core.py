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
import webbrowser
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFont

APP_NAME = "MiraBox Control"
APP_ROOT = Path(__file__).resolve().parent
APP_VERSION_FALLBACK = "0.6.8"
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
# HSV293S wire IDs run down columns from right to left, while the app and
# preset profiles use the natural visual order (left-to-right, top-to-bottom).
VISUAL_TO_DEVICE_KEY = (13, 10, 7, 4, 1, 14, 11, 8, 5, 2, 15, 12, 9, 6, 3)
DEVICE_TO_VISUAL_KEY = {device: visual for visual, device in enumerate(VISUAL_TO_DEVICE_KEY, 1)}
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
]
CATALOG = {label: kind for _, label, kind in FUNCTIONS}
FUNCTION_ICONS = {
    "none": "action-unavailable-symbolic",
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
    ("GNOME", "Suspender equipo", "command", "systemctl suspend", "sleep", "system-suspend-symbolic"),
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
    return {"label": f"Tecla {i}", "kind": "none", "value": "", "icon": ""}


def blank_scene(name="Default"):
    return {"name": name, "linked_app": "", "pages": [{"name": "Page 1", "keys": {str(i): key_default(i) for i in range(1, KEYS + 1)}}], "page": 0}


def defaults():
    return {"selected_scene": "Default", "scenes": {"Default": blank_scene()}, "settings": {"brightness": 80, "show_titles": True, "title_position": "Bottom", "font_size": 11, "start_on_login": False, "start_minimized": False, "auto_check_updates": True, "background_image": "", "show_boot_logo_on_close": True, "show_splash_animation": True}}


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


@lru_cache(maxsize=64)
def _recolored_icon(icon_path, mtime):
    """Open the icon, thumbnail to 48*SS px, recolor near-black marks for contrast.

    Cached on (path, file mtime) so repeated uploads don't re-scan pixels.
    """
    icon = Image.open(icon_path).convert("RGBA")
    icon.thumbnail((48 * _SS, 48 * _SS), Image.Resampling.LANCZOS)
    # Recolor near-black official marks for reliable contrast while
    # preserving brand colors on the other supplied official marks.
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
    digest = hashlib.sha1(f"{src.resolve()}|{mtime}".encode("utf-8")).hexdigest()[:16]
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


def render_key(i, item, settings):
    """Render the 85x85 key art and write it to CONFIG_DIR/preview-<i>.jpg (quality=92).

    Returns the output Path.
    """
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)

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
    image = Image.new("RGB", (W, H), "#15181d")
    draw = ImageDraw.Draw(image)
    icon_path = _resolve_icon_path(item.get("icon", ""))
    icon_name = icon_path.stem.casefold() if icon_path else ""
    base, glow = palettes.get(icon_name, ("#20252d", "#596a7d"))
    top = tuple(int(base[n:n+2], 16) for n in (1, 3, 5))
    accent = tuple(int(glow[n:n+2], 16) for n in (1, 3, 5))
    bg_setting = str(settings.get("background_image", "") or "").strip()
    bg_file = Path(bg_setting) if bg_setting else None
    used_bg = False
    if bg_file and bg_file.is_file():
        try:
            wall = _wallpaper_canvas(str(bg_file), bg_file.stat().st_mtime)
            col, row = (i - 1) % 5, (i - 1) // 5
            crop = wall.crop((col * W, row * H, (col + 1) * W, (row + 1) * H))
            image.paste(crop, (0, 0))
            draw.rounded_rectangle((4 * S, 3 * S, 81 * S, 63 * S), radius=13 * S, outline=tuple(round(c * 0.85) for c in accent), width=S)
            used_bg = True
        except Exception as exc:
            logging.warning("Background image ignored (%s): %s", bg_file, exc)
    if not used_bg:
        # Rounded inset with a subtle two-stop vertical gradient.
        for y in range(60 * S):
            t = y / (60 * S - 1)
            color = tuple(round(top[c] * (1 - t) + accent[c] * t * 0.62) for c in range(3))
            draw.line((4 * S, 3 * S + y, 81 * S, 3 * S + y), fill=color)
        draw.rounded_rectangle((4 * S, 3 * S, 81 * S, 63 * S), radius=13 * S, outline=tuple(round(c * 0.9) for c in accent), width=S)
    if icon_path and icon_path.is_file():
        try:
            icon = _recolored_icon(str(icon_path), icon_path.stat().st_mtime)
            image.paste(icon, ((W - icon.width) // 2, 8 * S + (49 * S - icon.height) // 2), icon)
        except Exception: pass
    else:
        draw.rounded_rectangle((13 * S, 9 * S, 72 * S, 66 * S), radius=9 * S, fill="#30353a")
        label = (item.get("label") or f"KEY {i}").strip()[:18]
        rows = [label[n:n+9] for n in range(0, len(label), 9)][:2]
        for row_idx, row in enumerate(rows):
            row_font = font(10 * S, True)
            box = draw.textbbox((0, 0), row, font=row_font)
            draw.text(((W - (box[2] - box[0])) / 2, 29 * S + row_idx * 13 * S), row, font=row_font, fill="#f2f2f2")
    if settings.get("show_titles", True) and item.get("icon"):
        top = settings.get("title_position", "Bottom") == "Top"
        draw.rectangle((0, 0, W, 20 * S) if top else (0, 62 * S, W, H), fill="#111315")
        title = item.get("label", "")[:16]
        title_font = font(max(8, min(15, int(settings.get("font_size", 11)) - 2)) * S, True)
        bbox = draw.textbbox((0, 0), title, font=title_font)
        y = 4 * S if top else 67 * S
        draw.text(((W - (bbox[2] - bbox[0])) / 2, y), title, font=title_font, fill="#f2f2f2")
    # Clip the whole art to a soft rounded-rectangle canvas so tile corners
    # are rounded (gradient rows are no longer hard-clipped to a rectangle).
    art = image.convert("RGBA")
    mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, W - 1, H - 1), radius=13 * S, fill=255)
    art.putalpha(mask)
    canvas = Image.alpha_composite(Image.new("RGBA", (W, H), (0x15, 0x18, 0x1d, 255)), art)
    # StreamDock's model encoder owns the HSV293S rotation. Keep the artwork
    # upright here; pre-rotating it would make the physical key appear sideways.
    canvas = canvas.convert("RGB").resize((85, 85), Image.Resampling.BOX)
    path = CONFIG_DIR / f"preview-{i}.jpg"
    canvas.save(path, quality=92)
    return path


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
        device = next((d for d in devices if d.vendor_id == 0x5548 and d.product_id == 0x6670), None)
        if device is None:
            logging.warning("No se detectó HSV293S (5548:6670).")
            return None
        if not device.open():
            raise RuntimeError("No se pudo abrir HID; comprueba permisos y cierra otra app del dispositivo.")
        device.init()
        # Register input handling immediately after init so image uploads
        # cannot delay or race the button reader.
        if callback is not None:
            device.set_key_callback(callback)
        device.set_brightness(int((settings or {}).get("brightness", 80)))
        logging.info("MiraBox connected; key callback registered")
        return device
    except Exception as exc:
        logging.exception("Connect failed: %s", exc)
        return None


def upload_device_keys(device, keys_provider, settings, key_numbers=None):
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
    for i in numbers:
        device_key = VISUAL_TO_DEVICE_KEY[i - 1]
        try:
            result = device.set_key_image(device_key, str(render_key(i, keys[str(i)], settings)))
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
        device.close(notify=should_restore)
    except TypeError:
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

    def _notify_keysym(self, bus, session_handle, keysym, state):
        _Gio, GLib = _get_gio_glib()
        bus.call_sync(
            "org.freedesktop.portal.Desktop",
            "/org/freedesktop/portal/desktop",
            "org.freedesktop.portal.RemoteDesktop",
            "NotifyKeyboardKeysym",
            GLib.Variant("(oa{sv}iu)", (session_handle, {}, int(keysym), int(state))),
            None,
            _Gio.DBusCallFlags.NONE,
            3000,
            None,
        )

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
                    for ch in text:
                        ks = _char_to_keysym(ch)
                        self._notify_keysym(bus, session, ks, 1)
                        time.sleep(0.008)
                        self._notify_keysym(bus, session, ks, 0)
                        time.sleep(0.008)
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
