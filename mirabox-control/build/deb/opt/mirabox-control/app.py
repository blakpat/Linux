#!/usr/bin/env python3
"""MiraBox HSV293S desktop controller, with a StreamDock-style workspace."""
from __future__ import annotations

import json
import logging
import os
import queue
import time
import shlex
import shutil
import subprocess
import threading
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

# Debian package installs the Python dependencies here. Source checkouts use venv.
VENDOR = Path(__file__).resolve().parent / "vendor"
if VENDOR.exists():
    import sys
    sys.path.insert(0, str(VENDOR))

from PIL import Image, ImageDraw, ImageFont, ImageTk

APP_NAME = "MiraBox Control"
CONFIG_DIR = Path.home() / ".config" / "mirabox-control"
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
    ("Stream Dock", "Create Folder", "folder"),
    ("Stream Dock", "Back", "back_scene"),
    ("Stream Dock", "Previous Page", "page_prev"),
    ("Stream Dock", "Next Page", "page_next"),
    ("Stream Dock", "Go to Page", "page_go"),
    ("Stream Dock", "Switch Scene", "scene"),
    ("Toolbox", "Open", "app"),
    ("Toolbox", "Website", "url"),
    ("Toolbox", "Hotkey", "hotkey"),
    ("Toolbox", "Text", "text"),
    ("Toolbox", "Operation Flow", "sequence"),
    ("Multimedia", "Play / Pause", "media_play"),
    ("Multimedia", "Next Track", "media_next"),
    ("Multimedia", "Previous Track", "media_prev"),
    ("Multimedia", "Volume Up", "volume_up"),
    ("Multimedia", "Volume Down", "volume_down"),
    ("Multimedia", "Mute", "mute"),
    ("Multimedia", "Mute Microphone", "mic_mute"),
    ("Device", "Brightness Up", "brightness_up"),
    ("Device", "Brightness Down", "brightness_down"),
]
CATALOG = {label: kind for _, label, kind in FUNCTIONS}
PRESET_ICONS = {
    "obs":"obs", "twitch":"twitch", "youtube studio":"youtube", "youtube music":"youtube",
    "discord":"discord", "browser":"firefox", "firefox":"firefox", "zoom":"zoom", "google meet":"meet",
    "calendar":"calendar", "google drive":"drive", "spotify":"spotify", "gimp":"gimp", "kdenlive":"kdenlive", "vlc":"vlc",
    "files":"files", "terminal":"terminal", "calculator":"calculator", "text editor":"text-editor", "screenshot":"screenshot",
    "mute mic":"mic-mute", "mute audio":"mute", "play / pause":"media-play", "track next":"media-next", "track prev":"media-prev",
    "volume +":"volume-up", "volume −":"volume-down", "volume -":"volume-down", "copy":"keyboard", "paste":"keyboard",
    "cut":"keyboard", "undo":"keyboard", "redo":"keyboard", "save":"keyboard", "select all":"keyboard", "switch app":"keyboard",
    "next page":"page-next", "prev page":"page-prev", "brightness −":"brightness",
}


def preset(name, description, requirements, actions):
    """Return a named 15-key scene template. Actions map 1-based key to kind/value."""
    return {"name": name, "description": description, "requirements": requirements, "actions": actions}


PRESETS = [
    preset("Streaming · OBS Studio", "Atajos habituales para emitir y controlar audio. Los controles de escenas y emisión se dejan editables para que coincidan con tus hotkeys de OBS.", "OBS Studio y, opcionalmente, Firefox/Discord", {
        1:("OBS", "app", "obs"), 2:("Twitch", "url", "https://dashboard.twitch.tv/"), 3:("YouTube Studio", "url", "https://studio.youtube.com/"),
        4:("Mute mic", "mic_mute", ""), 5:("Play / pause", "media_play", ""), 6:("Track prev", "media_prev", ""), 7:("Track next", "media_next", ""),
        8:("Volume −", "volume_down", ""), 9:("Volume +", "volume_up", ""), 10:("Mute audio", "mute", ""), 11:("Discord", "app", "discord"),
        12:("Browser", "app", "firefox"), 13:("Next page", "page_next", ""), 14:("Prev page", "page_prev", ""), 15:("Brightness −", "brightness_down", ""),
    }),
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
    return {"label": f"Key {i}", "kind": "none", "value": "", "icon": ""}


def blank_scene(name="Default"):
    return {"name": name, "linked_app": "", "pages": [{"name": "Page 1", "keys": {str(i): key_default(i) for i in range(1, KEYS + 1)}}], "page": 0}


def defaults():
    return {"selected_scene": "Default", "scenes": {"Default": blank_scene()}, "settings": {"brightness": 80, "show_titles": True, "title_position": "Bottom", "font_size": 11, "start_on_login": False, "start_minimized": False}}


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
        if Path(path).exists(): return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def render_key(i, item, settings):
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
    }
    image = Image.new("RGB", (85, 85), "#15181d")
    draw = ImageDraw.Draw(image)
    icon_path = Path(item.get("icon", "")) if item.get("icon") else None
    icon_name = icon_path.stem.casefold() if icon_path else ""
    base, glow = palettes.get(icon_name, ("#20252d", "#596a7d"))
    # Rounded inset with a subtle two-stop vertical gradient.
    top = tuple(int(base[n:n+2], 16) for n in (1, 3, 5))
    accent = tuple(int(glow[n:n+2], 16) for n in (1, 3, 5))
    for y in range(60):
        t = y / 59
        color = tuple(round(top[c] * (1-t) + accent[c] * t * 0.62) for c in range(3))
        draw.line((4, 3+y, 81, 3+y), fill=color)
    draw.rounded_rectangle((4, 3, 81, 63), radius=13, outline=tuple(round(c*0.9) for c in accent), width=1)
    if icon_path and icon_path.is_file():
        try:
            icon = Image.open(icon_path).convert("RGBA")
            icon.thumbnail((48, 48), Image.Resampling.LANCZOS)
            # Recolor near-black official marks for reliable contrast while
            # preserving brand colors on the other supplied official marks.
            pixels = icon.load()
            for py in range(icon.height):
                for px in range(icon.width):
                    r, g, b, a = pixels[px, py]
                    if a and max(r, g, b) < 70:
                        pixels[px, py] = (245, 247, 250, a)
            image.paste(icon, ((85-icon.width)//2, 8+(49-icon.height)//2), icon)
        except Exception: pass
    else:
        draw.rounded_rectangle((13, 9, 72, 66), radius=9, fill="#30353a")
        label = (item.get("label") or f"KEY {i}").strip()[:18]
        rows = [label[n:n+9] for n in range(0, len(label), 9)][:2]
        for row_idx, row in enumerate(rows):
            box = draw.textbbox((0, 0), row, font=font(10, True))
            draw.text(((85-(box[2]-box[0]))/2, 29 + row_idx*13), row, font=font(10, True), fill="#f2f2f2")
    if settings.get("show_titles", True) and item.get("icon"):
        top = settings.get("title_position", "Bottom") == "Top"
        draw.rectangle((0, 0, 85, 20) if top else (0, 62, 85, 85), fill="#111315")
        title = item.get("label", "")[:16]
        title_font = font(max(8, min(15, int(settings.get("font_size", 11))-2)), True)
        bbox = draw.textbbox((0, 0), title, font=title_font)
        y = 4 if top else 67
        draw.text(((85-(bbox[2]-bbox[0]))/2, y), title, font=title_font, fill="#f2f2f2")
    path = CONFIG_DIR / f"preview-{i}.jpg"
    # StreamDock's model encoder owns the HSV293S rotation. Keep the artwork
    # upright here; pre-rotating it would make the physical key appear sideways.
    image.save(path, quality=92)
    return path


class MiraBoxApp:
    def __init__(self, root):
        self.root = root
        self.root.title("StreamDock")
        self.root.geometry("1420x900")
        self.root.minsize(1040, 700)
        self.root.configure(bg=BG)
        self.data = load_profile()
        self._loading_properties = False
        self._upload_job = None
        self.device = None
        self.manager = None
        self.events = queue.Queue()
        self._last_key_action = {}
        self.selected_key = 1
        self.pending_kind = None
        self.last_active_scene = None
        self.images = {}
        self._configure_style()
        self._build()
        self._refresh_all()
        self.root.after(120, self._drain_events)
        if self.data["settings"].get("start_minimized"):
            self.root.after(300, self.root.iconify)
        self.root.after(500, lambda: threading.Thread(target=self._connect, daemon=True).start())
        self.root.after(5000, self._check_app_scene)
        self.root.protocol("WM_DELETE_WINDOW", self.close)

    @property
    def scene(self): return self.data["scenes"][self.data["selected_scene"]]
    @property
    def page(self):
        self.scene["page"] = max(0, min(self.scene["page"], len(self.scene["pages"])-1))
        return self.scene["pages"][self.scene["page"]]
    @property
    def keys(self): return self.page["keys"]

    def _configure_style(self):
        style = ttk.Style(); style.theme_use("clam")
        style.configure("Treeview", background=PANEL, foreground=TEXT, fieldbackground=PANEL, rowheight=27, borderwidth=0)
        style.map("Treeview", background=[("selected", "#31506a")], foreground=[("selected", "#ffffff")])
        style.configure("TCombobox", fieldbackground=PANEL2, background=PANEL2, foreground=TEXT, arrowcolor=TEXT)
        style.configure("TNotebook", background=PANEL, borderwidth=0)
        style.configure("TNotebook.Tab", background=PANEL2, foreground=TEXT, padding=(12, 7))

    def panel(self, parent, **kwargs):
        return tk.Frame(parent, bg=PANEL, highlightbackground=LINE, highlightthickness=1, **kwargs)

    def button(self, parent, text, command, primary=False, **kwargs):
        return tk.Button(parent, text=text, command=command, bg=ACCENT if primary else PANEL2, fg="#ffffff" if primary else TEXT,
                         activebackground="#6cb7ef" if primary else "#363a3f", activeforeground="white", bd=0,
                         padx=10, pady=7, font=("DejaVu Sans", 9, "bold" if primary else "normal"), cursor="hand2", **kwargs)

    def _build(self):
        # Official product information architecture: toolbar, scenes, device surface, library, properties.
        self.toolbar = tk.Frame(self.root, bg="#25282b", height=50, highlightbackground=LINE, highlightthickness=1)
        self.toolbar.pack(fill="x"); self.toolbar.pack_propagate(False)
        tk.Label(self.toolbar, text="StreamDock", bg="#25282b", fg=TEXT, font=("DejaVu Sans", 13, "bold")).pack(side="left", padx=(18, 22))
        self.device_name = tk.Label(self.toolbar, text="MiraBox HSV293S  ▾", bg="#25282b", fg=TEXT, font=("DejaVu Sans", 10))
        self.device_name.pack(side="left")
        self.connection_dot = tk.Label(self.toolbar, text="●  Buscando dispositivo", bg="#25282b", fg="#d0a956", font=("DejaVu Sans", 9))
        self.connection_dot.pack(side="left", padx=18)
        self.button(self.toolbar, "Tienda / recursos", lambda: webbrowser.open("https://space.mirabox.net/" )).pack(side="right", padx=(2, 12))
        self.button(self.toolbar, "Guía", lambda: webbrowser.open("https://mirabox.net/blogs/tutorial/beginner-s-guide-introduction-to-the-streamdock-software-interface")).pack(side="right", padx=2)
        self.button(self.toolbar, "Reconectar", lambda: threading.Thread(target=self._connect, daemon=True).start()).pack(side="right", padx=2)
        self.button(self.toolbar, "⚙ Ajustes", self.open_settings).pack(side="right", padx=2)

        body = tk.Frame(self.root, bg=BG); body.pack(fill="both", expand=True, padx=10, pady=10)
        body.grid_columnconfigure(0, weight=0, minsize=218); body.grid_columnconfigure(1, weight=1); body.grid_columnconfigure(2, weight=0, minsize=272); body.grid_rowconfigure(0, weight=1)
        self._build_scenes(body); self._build_device(body); self._build_library(body)

        self.status = tk.StringVar(value="Listo")
        foot = tk.Frame(self.root, bg="#222528", height=28); foot.pack(fill="x", side="bottom"); foot.pack_propagate(False)
        tk.Label(foot, textvariable=self.status, bg="#222528", fg=SUBTLE, font=("DejaVu Sans", 9)).pack(side="left", padx=12)
        self._label(foot, "MiraBox HSV293S · 15 teclas", side="right", padx=12)

    def _label(self, parent, text, **kwargs):
        side = kwargs.pop("side", None); padx = kwargs.pop("padx", 0)
        w = tk.Label(parent, text=text, bg=parent.cget("bg"), fg=kwargs.pop("fg", SUBTLE), font=kwargs.pop("font", ("DejaVu Sans", 9)), **kwargs)
        if side: w.pack(side=side, padx=padx)
        return w

    def _build_scenes(self, body):
        box = self.panel(body, padx=10, pady=10); box.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        self._label(box, "ESCENAS", fg=TEXT, font=("DejaVu Sans", 9, "bold")).pack(anchor="w", pady=(2, 8))
        self.scene_list = tk.Listbox(box, bg=PANEL, fg=TEXT, selectbackground="#31506a", selectforeground="white", relief="flat", activestyle="none", height=12, font=("DejaVu Sans", 10))
        self.scene_list.pack(fill="x"); self.scene_list.bind("<<ListboxSelect>>", self._scene_selected)
        controls = tk.Frame(box, bg=PANEL); controls.pack(fill="x", pady=(8, 14))
        self.button(controls, "+", self.add_scene, primary=True, width=3).pack(side="left")
        self.button(controls, "Duplicar", self.duplicate_scene).pack(side="left", padx=4)
        self.button(controls, "⋯", self.scene_menu, width=3).pack(side="left")
        self.button(box, "Presets populares…", self.open_presets, primary=True).pack(fill="x", pady=(0, 14))
        self._label(box, "DISPOSITIVO", fg=TEXT, font=("DejaVu Sans", 9, "bold")).pack(anchor="w", pady=(3, 7))
        self.device_card = tk.Frame(box, bg=PANEL2, padx=10, pady=10); self.device_card.pack(fill="x")
        tk.Label(self.device_card, text="MiraBox 293S", bg=PANEL2, fg=TEXT, font=("DejaVu Sans", 10, "bold")).pack(anchor="w")
        tk.Label(self.device_card, text="HSV293S · VID 5548 / PID 6670\n15 teclas · conexión USB", bg=PANEL2, fg=SUBTLE, font=("DejaVu Sans", 8), justify="left").pack(anchor="w", pady=(5, 0))
        self._label(box, "CAMBIO AUTOMÁTICO", fg=TEXT, font=("DejaVu Sans", 9, "bold")).pack(anchor="w", pady=(16, 5))
        self.link_entry = tk.Entry(box, bg=PANEL2, fg=TEXT, insertbackground=TEXT, relief="flat", font=("DejaVu Sans", 9))
        self.link_entry.pack(fill="x", ipady=6)
        tk.Label(box, text="Proceso de la app (ej. obs)", bg=PANEL, fg=SUBTLE, font=("DejaVu Sans", 8)).pack(anchor="w", pady=(4, 6))
        self.button(box, "Guardar vínculo", self.save_scene_link).pack(anchor="w")
        self._label(box, "Gestiona escenas y vincúlalas\na aplicaciones de escritorio.", fg=SUBTLE, font=("DejaVu Sans", 8), justify="left").pack(anchor="w", side="bottom", pady=12)

    def _build_device(self, body):
        mid = tk.Frame(body, bg=BG); mid.grid(row=0, column=1, sticky="nsew", padx=(0, 8)); mid.grid_rowconfigure(0, weight=1); mid.grid_columnconfigure(0, weight=1)
        deck = self.panel(mid, padx=18, pady=14); deck.grid(row=0, column=0, sticky="nsew"); deck.grid_rowconfigure(1, weight=1); deck.grid_columnconfigure(0, weight=1)
        hdr = tk.Frame(deck, bg=PANEL); hdr.grid(row=0, column=0, sticky="ew")
        self.scene_heading = tk.Label(hdr, text="Default", bg=PANEL, fg=TEXT, font=("DejaVu Sans", 14, "bold")); self.scene_heading.pack(side="left")
        self.page_heading = tk.Label(hdr, text="Page 1", bg=PANEL, fg=SUBTLE, font=("DejaVu Sans", 9)); self.page_heading.pack(side="left", padx=12)
        self.button(hdr, "＋ Página", self.add_page).pack(side="right")
        self.button(hdr, "Renombrar", self.rename_page).pack(side="right", padx=5)

        area = tk.Frame(deck, bg="#16181a", padx=22, pady=22, highlightbackground="#3c4145", highlightthickness=1)
        area.grid(row=1, column=0, sticky="nsew", pady=(16, 13)); area.grid_rowconfigure(0, weight=1); area.grid_columnconfigure(0, weight=1)
        # A subdued deck bezel is based on the physical 5 × 3 control layout.
        self.key_grid = tk.Frame(area, bg="#16181a"); self.key_grid.grid(row=0, column=0)
        self.key_widgets = {}
        for i in range(1, KEYS + 1):
            r, c = divmod(i-1, 5)
            wrapper = tk.Frame(self.key_grid, bg="#0e1012", padx=4, pady=4, highlightthickness=2, highlightbackground="#44494d")
            wrapper.grid(row=r, column=c, padx=7, pady=7)
            canvas = tk.Canvas(wrapper, width=102, height=102, bg="#151719", highlightthickness=0, cursor="hand2")
            canvas.pack(); canvas.bind("<Button-1>", lambda _e, n=i: self.select_key(n))
            canvas.bind("<Button-3>", lambda _e, n=i: self.key_menu(n))
            self.key_widgets[i] = (wrapper, canvas)
        page_row = tk.Frame(deck, bg=PANEL); page_row.grid(row=2, column=0, sticky="ew")
        self.button(page_row, "‹", lambda: self.change_page(-1), width=3).pack(side="left")
        self.page_buttons = tk.Frame(page_row, bg=PANEL); self.page_buttons.pack(side="left", padx=10)
        self.button(page_row, "›", lambda: self.change_page(1), width=3).pack(side="left")
        self.button(page_row, "Exportar escena", self.export_scene).pack(side="right")

        props = self.panel(mid, padx=14, pady=10); props.grid(row=1, column=0, sticky="ew", pady=(8, 0))
        props.grid_columnconfigure(1, weight=1)
        self.selected_header = tk.Label(props, text="Propiedades de tecla 1", bg=PANEL, fg=TEXT, font=("DejaVu Sans", 10, "bold")); self.selected_header.grid(row=0, column=0, columnspan=4, sticky="w", pady=(0, 8))
        tk.Label(props, text="Título", bg=PANEL, fg=SUBTLE, font=("DejaVu Sans", 9)).grid(row=1, column=0, sticky="w", padx=(0, 8))
        self.title_var = tk.StringVar(); self.title_entry = tk.Entry(props, textvariable=self.title_var, bg=PANEL2, fg=TEXT, insertbackground=TEXT, relief="flat", font=("DejaVu Sans", 9)); self.title_entry.grid(row=1, column=1, sticky="ew", ipady=6)
        self.title_var.trace_add("write", lambda *_: self._property_changed())
        tk.Label(props, text="Función", bg=PANEL, fg=SUBTLE, font=("DejaVu Sans", 9)).grid(row=2, column=0, sticky="w", padx=(0, 8), pady=(8, 0))
        self.kind_var = tk.StringVar(); self.kind_combo = ttk.Combobox(props, textvariable=self.kind_var, values=[label for _, label, _ in FUNCTIONS], state="readonly", font=("DejaVu Sans", 9)); self.kind_combo.grid(row=2, column=1, sticky="ew", pady=(8, 0)); self.kind_combo.bind("<<ComboboxSelected>>", self._kind_changed)
        tk.Label(props, text="Valor", bg=PANEL, fg=SUBTLE, font=("DejaVu Sans", 9)).grid(row=3, column=0, sticky="w", padx=(0, 8), pady=(8, 0))
        self.value_var = tk.StringVar(); self.value_entry = tk.Entry(props, textvariable=self.value_var, bg=PANEL2, fg=TEXT, insertbackground=TEXT, relief="flat", font=("DejaVu Sans", 9)); self.value_entry.grid(row=3, column=1, sticky="ew", pady=(8, 0), ipady=6); self.value_var.trace_add("write", lambda *_: self._property_changed())
        actions = tk.Frame(props, bg=PANEL); actions.grid(row=1, column=2, rowspan=3, padx=(10, 0), sticky="ns")
        self.button(actions, "Elegir icono…", self.choose_icon).pack(fill="x")
        self.flow_btn = self.button(actions, "Editar Operation Flow…", self.edit_flow)
        self.flow_btn.pack(fill="x", pady=(4, 0))
        self.button(actions, "Copiar", self.copy_key).pack(fill="x", pady=4)
        self.button(actions, "Pegar", self.paste_key).pack(fill="x")
        self.button(actions, "Eliminar acción", self.clear_key).pack(fill="x", pady=(4, 0))

    def _build_library(self, body):
        box = self.panel(body, padx=10, pady=10); box.grid(row=0, column=2, sticky="nsew")
        self._label(box, "BIBLIOTECA DE FUNCIONES", fg=TEXT, font=("DejaVu Sans", 9, "bold")).pack(anchor="w", pady=(2, 10))
        self.library_tabs = tk.Frame(box, bg=PANEL); self.library_tabs.pack(fill="x")
        self.category = tk.StringVar(value="Todas")
        self.category_box = ttk.Combobox(self.library_tabs, textvariable=self.category, values=["Todas", "Stream Dock", "Toolbox", "Multimedia", "Device"], state="readonly")
        self.category_box.pack(fill="x"); self.category_box.bind("<<ComboboxSelected>>", lambda _e: self._fill_library())
        self.search_var = tk.StringVar()
        search = tk.Entry(box, textvariable=self.search_var, bg=PANEL2, fg=TEXT, insertbackground=TEXT, relief="flat", font=("DejaVu Sans", 9))
        search.pack(fill="x", pady=(8, 8), ipady=7); self.search_var.trace_add("write", lambda *_: self._fill_library())
        self.function_list = tk.Listbox(box, bg=PANEL, fg=TEXT, selectbackground="#31506a", selectforeground="white", relief="flat", activestyle="none", font=("DejaVu Sans", 9), height=18)
        self.function_list.pack(fill="both", expand=True); self.function_list.bind("<Double-Button-1>", self.assign_selected_function)
        self.function_list.bind("<ButtonPress-1>", self._library_press)
        self.root.bind_all("<ButtonRelease-1>", self._library_release, add="+")
        self._label(box, "Haz doble clic en una función\npara asignarla a la tecla seleccionada.", fg=SUBTLE, font=("DejaVu Sans", 8), justify="left").pack(anchor="w", pady=(10, 8))
        self.button(box, "Añadir a tecla seleccionada", self.assign_selected_function, primary=True).pack(fill="x")
        self.button(box, "Importar escena…", self.import_scene).pack(fill="x", pady=(6, 0))
        self._fill_library()

    def _fill_library(self):
        if not hasattr(self, "function_list"): return
        self.function_list.delete(0, "end")
        category, query = self.category.get(), self.search_var.get().casefold()
        self.visible_functions = []
        for group, label, kind in FUNCTIONS:
            if category != "Todas" and category != group: continue
            if query and query not in f"{group} {label}".casefold(): continue
            self.visible_functions.append((group, label, kind))
            self.function_list.insert("end", f"{group}   ·   {label}")

    def _scene_selected(self, _event=None):
        selection = self.scene_list.curselection()
        if not selection: return
        names = list(self.data["scenes"])
        if selection[0] < len(names):
            self.data["selected_scene"] = names[selection[0]]; self._refresh_all(); save_profile(self.data)

    def _refresh_all(self):
        names = list(self.data["scenes"])
        self.scene_list.delete(0, "end")
        for name in names: self.scene_list.insert("end", ("●  " if name == self.data["selected_scene"] else "   ") + name)
        current = names.index(self.data["selected_scene"]); self.scene_list.selection_set(current)
        self.scene_heading.configure(text=self.data["selected_scene"])
        self.page_heading.configure(text=self.page["name"])
        self.link_entry.delete(0, "end"); self.link_entry.insert(0, self.scene.get("linked_app", ""))
        self._refresh_pages(); self._refresh_keys(); self._refresh_properties()
        self._upload_device_keys()

    def _refresh_pages(self):
        for child in self.page_buttons.winfo_children(): child.destroy()
        for idx, page in enumerate(self.scene["pages"]):
            active = idx == self.scene["page"]
            self.button(self.page_buttons, str(idx+1), lambda n=idx: self.goto_page(n), primary=active, width=3).pack(side="left", padx=2)

    def _refresh_keys(self):
        for i, (wrapper, canvas) in self.key_widgets.items():
            item = self.keys[str(i)]; wrapper.configure(highlightbackground=ACCENT if i == self.selected_key else "#44494d")
            canvas.delete("all")
            if item.get("icon") and Path(item["icon"]).is_file():
                try:
                    im = Image.open(item["icon"]).convert("RGB"); im.thumbnail((98, 98), Image.Resampling.LANCZOS)
                    self.images[i] = ImageTk.PhotoImage(im); canvas.create_image(51, 51, image=self.images[i])
                except Exception: pass
            else:
                canvas.create_rectangle(8, 8, 94, 94, fill="#2a2d30", outline="#454a4e", width=1)
                canvas.create_text(51, 37, text=f"{i:02d}", fill="#9ba1a8", font=("DejaVu Sans", 9, "bold"))
                canvas.create_text(51, 59, text=item.get("label", f"Key {i}")[:14], fill="#f0f1f2", font=("DejaVu Sans", 9, "bold"), width=84)
            if item.get("icon") and self.data["settings"].get("show_titles", True):
                canvas.create_rectangle(1, 78, 101, 101, fill="#111315", outline="")
                canvas.create_text(51, 89, text=item.get("label", "")[:17], fill="#ffffff", font=("DejaVu Sans", 8, "bold"), width=96)

    def _refresh_properties(self):
        item = self.keys[str(self.selected_key)]
        self._loading_properties = True
        self.selected_header.configure(text=f"Propiedades de tecla {self.selected_key}")
        self.title_var.set(item.get("label", ""))
        labels = {kind: label for label, kind in CATALOG.items()}
        self.kind_var.set(labels.get(item.get("kind"), ""))
        self.value_var.set(item.get("value", ""))
        if item.get("kind") == "sequence": self.flow_btn.pack(fill="x", pady=(4, 0))
        else: self.flow_btn.pack_forget()
        self.value_entry.configure(state="normal" if item.get("kind") not in ("none", "page_prev", "page_next", "brightness_up", "brightness_down", "media_play", "media_next", "media_prev", "volume_up", "volume_down", "mute") else "disabled")
        self._loading_properties = False

    def select_key(self, i):
        self.selected_key = i
        self._refresh_keys(); self._refresh_properties()
        self.status.set(f"Tecla {i} seleccionada")

    def _property_changed(self):
        if self._loading_properties or not hasattr(self, "title_var") or not hasattr(self, "value_var"): return
        item = self.keys[str(self.selected_key)]
        item["label"] = self.title_var.get()[:30]
        item["value"] = self.value_var.get()
        save_profile(self.data)
        self._refresh_keys()
        if self.device:
            if self._upload_job:
                try: self.root.after_cancel(self._upload_job)
                except Exception: pass
            key = self.selected_key
            self._upload_job = self.root.after(500, lambda: self._upload_device_keys([key]))

    def _upload_device_keys(self, key_numbers=None):
        device = self.device
        if not device: return
        numbers = list(key_numbers or range(1, KEYS + 1))
        errors = []
        for i in numbers:
            try:
                device_key = VISUAL_TO_DEVICE_KEY[i - 1]
                result = device.set_key_image(device_key, str(render_key(i, self.keys[str(i)], self.data["settings"])))
                if result == -1: errors.append(i)
            except Exception as exc:
                errors.append(i)
                self.events.put(("status", f"No se pudo cargar la tecla {i}: {exc}"))
        try:
            device.refresh()
        except Exception as exc:
            self.events.put(("status", f"No se pudo refrescar el MiraBox: {exc}"))
        if errors: self.events.put(("status", f"No se pudieron cargar las teclas: {', '.join(map(str, errors))}"))
        else: self.events.put(("status", f"Pantalla actualizada · {len(numbers)} teclas"))

    def _kind_changed(self, _e=None):
        label = self.kind_var.get(); kind = CATALOG.get(label, "none")
        self.keys[str(self.selected_key)]["kind"] = kind
        self._refresh_properties(); save_profile(self.data); self._refresh_keys()

    def assign_selected_function(self, _event=None):
        sel = self.function_list.curselection()
        if not sel: return
        _, label, kind = self.visible_functions[sel[0]]
        self._assign_function(label, kind)

    def _library_press(self, event):
        index = self.function_list.nearest(event.y)
        self.dragged_function = self.visible_functions[index] if 0 <= index < len(self.visible_functions) else None

    def _library_release(self, event):
        if not getattr(self, "dragged_function", None): return
        target = self.root.winfo_containing(event.x_root, event.y_root)
        key = next((i for i, (_, canvas) in self.key_widgets.items() if canvas == target), None)
        group, label, kind = self.dragged_function
        self.dragged_function = None
        if key:
            self.select_key(key); self._assign_function(label, kind)

    def _assign_function(self, label, kind):
        item = self.keys[str(self.selected_key)]; item["kind"] = kind
        if kind == "folder":
            name = simpledialog.askstring("Crear carpeta", "Nombre de la carpeta:", parent=self.root)
            if not name: item["kind"] = "none"; self._refresh_properties(); return
            name = name.strip()
            if name in self.data["scenes"]: messagebox.showerror("Nombre ocupado", "Ya hay una escena o carpeta con ese nombre."); item["kind"] = "none"; self._refresh_properties(); return
            folder = blank_scene(name); folder["parent"] = self.data["selected_scene"]; self.data["scenes"][name] = folder; item["value"] = name
        elif kind == "back_scene":
            item["value"] = self.scene.get("parent", "")
        self._refresh_properties(); save_profile(self.data); self._refresh_keys()
        self.status.set(f"{label} asignada a tecla {self.selected_key}")
        if kind == "sequence": self.edit_flow()
        if kind in ("app", "url", "hotkey", "text", "page_go", "scene"):
            self.value_entry.focus_set(); self.value_entry.selection_range(0, "end")

    def edit_flow(self):
        item = self.keys[str(self.selected_key)]
        win = tk.Toplevel(self.root); win.title("Operation Flow"); win.geometry("560x430"); win.configure(bg=PANEL); win.transient(self.root); win.grab_set()
        tk.Label(win, text="Operation Flow", bg=PANEL, fg=TEXT, font=("DejaVu Sans", 15, "bold")).pack(anchor="w", padx=18, pady=(16, 5))
        tk.Label(win, text="Una acción por línea: app:comando · url:https://… · hotkey:ctrl+s · text:mensaje", bg=PANEL, fg=SUBTLE, font=("DejaVu Sans", 9), wraplength=520, justify="left").pack(anchor="w", padx=18, pady=(0, 10))
        editor = tk.Text(win, bg=PANEL2, fg=TEXT, insertbackground=TEXT, relief="flat", font=("DejaVu Sans Mono", 10), wrap="word", padx=10, pady=10)
        editor.pack(fill="both", expand=True, padx=18, pady=(0, 12)); editor.insert("1.0", item.get("value", ""))
        self.button(win, "Guardar flujo", lambda: (self._save_flow(editor.get("1.0", "end-1c")), win.destroy()), primary=True).pack(anchor="e", padx=18, pady=(0, 14))

    def _save_flow(self, value):
        self.keys[str(self.selected_key)]["value"] = value
        self.value_var.set(value); save_profile(self.data); self.status.set("Operation Flow guardado")

    def choose_icon(self):
        path = filedialog.askopenfilename(title="Seleccionar icono", filetypes=[("Imágenes", "*.png *.jpg *.jpeg *.bmp *.gif"), ("Todos los archivos", "*.*")])
        if path:
            self.keys[str(self.selected_key)]["icon"] = path; save_profile(self.data); self._refresh_keys()

    def clear_key(self):
        self.keys[str(self.selected_key)] = key_default(self.selected_key); save_profile(self.data); self._refresh_all()

    def copy_key(self): self.clipboard_key = json.loads(json.dumps(self.keys[str(self.selected_key)])); self.status.set("Configuración copiada")
    def paste_key(self):
        if getattr(self, "clipboard_key", None):
            self.keys[str(self.selected_key)] = json.loads(json.dumps(self.clipboard_key)); save_profile(self.data); self._refresh_all()

    def key_menu(self, i):
        self.select_key(i); menu = tk.Menu(self.root, tearoff=0); menu.add_command(label="Copiar", command=self.copy_key); menu.add_command(label="Pegar", command=self.paste_key); menu.add_command(label="Eliminar acción", command=self.clear_key); menu.tk_popup(self.root.winfo_pointerx(), self.root.winfo_pointery())

    def add_scene(self):
        name = simpledialog.askstring("Nueva escena", "Nombre de la escena:", parent=self.root)
        if not name: return
        name = name.strip()
        if name in self.data["scenes"]: messagebox.showerror("Escena existente", "Ya hay una escena con ese nombre."); return
        self.data["scenes"][name] = blank_scene(name); self.data["selected_scene"] = name; save_profile(self.data); self._refresh_all()

    def open_presets(self):
        win = tk.Toplevel(self.root); win.title("Presets populares"); win.geometry("820x600"); win.minsize(760, 540); win.configure(bg=BG); win.transient(self.root); win.grab_set()
        shell = tk.Frame(win, bg=BG, padx=16, pady=14); shell.pack(fill="both", expand=True)
        tk.Label(shell, text="Presets populares", bg=BG, fg=TEXT, font=("DejaVu Sans", 18, "bold")).pack(anchor="w")
        tk.Label(shell, text="Elige una distribución de teclas. Se creará como una escena nueva y podrás editar cada acción después.", bg=BG, fg=SUBTLE, font=("DejaVu Sans", 9)).pack(anchor="w", pady=(4, 12))
        content = tk.Frame(shell, bg=BG); content.pack(fill="both", expand=True)
        content.grid_columnconfigure(1, weight=1); content.grid_rowconfigure(0, weight=1)
        left = self.panel(content, padx=8, pady=8); left.grid(row=0, column=0, sticky="nsw", padx=(0, 12))
        tk.Label(left, text="CONFIGURACIONES", bg=PANEL, fg=SUBTLE, font=("DejaVu Sans", 8, "bold")).pack(anchor="w", padx=4, pady=(2, 8))
        choices = tk.Listbox(left, bg=PANEL, fg=TEXT, selectbackground="#31506a", selectforeground="white", relief="flat", activestyle="none", width=27, height=10, font=("DejaVu Sans", 10))
        choices.pack(fill="y")
        for item in PRESETS: choices.insert("end", item["name"])
        right = self.panel(content, padx=14, pady=12); right.grid(row=0, column=1, sticky="nsew")
        title = tk.Label(right, text="", bg=PANEL, fg=TEXT, font=("DejaVu Sans", 13, "bold")); title.pack(anchor="w")
        description = tk.Label(right, text="", bg=PANEL, fg=SUBTLE, font=("DejaVu Sans", 9), justify="left", wraplength=500); description.pack(anchor="w", pady=(5, 3))
        requires = tk.Label(right, text="", bg=PANEL, fg="#b9c9d6", font=("DejaVu Sans", 8), justify="left", wraplength=500); requires.pack(anchor="w", pady=(0, 8))
        tk.Label(right, text="VISTA PREVIA · 5 × 3", bg=PANEL, fg=SUBTLE, font=("DejaVu Sans", 8, "bold")).pack(anchor="w", pady=(4, 5))
        preview = tk.Frame(right, bg="#16181a", padx=12, pady=12); preview.pack(anchor="center", expand=True)
        cells = []; cell_icons = []; self.preset_images = []
        for i in range(1, 16):
            cell = tk.Frame(preview, bg="#101214", width=92, height=68, highlightbackground="#40464b", highlightthickness=1)
            cell.grid(row=(i-1)//5, column=(i-1)%5, padx=3, pady=3); cell.grid_propagate(False)
            num = tk.Label(cell, text=f"{i:02d}", bg="#101214", fg="#7f8991", font=("DejaVu Sans", 7, "bold")); num.pack(anchor="nw", padx=5, pady=(3, 0))
            icon = tk.Label(cell, bg="#101214"); icon.pack(pady=(0, 0)); cell_icons.append(icon)
            label = tk.Label(cell, text="", bg="#101214", fg=TEXT, font=("DejaVu Sans", 8, "bold"), wraplength=82, justify="center"); label.pack(fill="x", padx=3, pady=(0, 3))
            cells.append(label)
        selected = {"index": 0}
        def display(index):
            selected["index"] = index; item = PRESETS[index]
            title.configure(text=item["name"]); description.configure(text=item["description"]); requires.configure(text="Aplicaciones: " + item["requirements"])
            for i, cell in enumerate(cells, start=1):
                action = item["actions"].get(i)
                cell.configure(text=action[0] if action else "—", fg=TEXT if action else "#626970")
                image_key = PRESET_ICONS.get(action[0].casefold(), "") if action else ""
                image_path = ASSET_DIR / f"{image_key}.png" if image_key else None
                if image_path and image_path.is_file():
                    im = Image.open(image_path).convert("RGBA"); im.thumbnail((28, 28), Image.Resampling.LANCZOS)
                    photo = ImageTk.PhotoImage(im); self.preset_images.append(photo); cell_icons[i-1].configure(image=photo)
                else: cell_icons[i-1].configure(image="")
        def selected_choice(_event=None):
            if choices.curselection(): display(choices.curselection()[0])
        choices.bind("<<ListboxSelect>>", selected_choice); choices.selection_set(0); display(0)
        buttons = tk.Frame(shell, bg=BG); buttons.pack(fill="x", pady=(12, 0))
        self.button(buttons, "Cancelar", win.destroy).pack(side="right")
        self.button(buttons, "Crear escena con este preset", lambda: self.apply_preset(selected["index"], win), primary=True).pack(side="right", padx=(0, 8))

    def apply_preset(self, index, win=None):
        template = PRESETS[index]
        base = template["name"]; name = base; suffix = 2
        while name in self.data["scenes"]:
            name = f"{base} ({suffix})"; suffix += 1
        scene = blank_scene(name)
        for key, (label, kind, value) in template["actions"].items():
            icon_name = PRESET_ICONS.get(label.casefold(), "")
            icon_path = ASSET_DIR / f"{icon_name}.png" if icon_name else None
            scene["pages"][0]["keys"][str(key)] = {"label": label, "kind": kind, "value": value, "icon": str(icon_path) if icon_path and icon_path.is_file() else ""}
        scene["preset"] = template["name"]
        self.data["scenes"][name] = scene; self.data["selected_scene"] = name
        save_profile(self.data); self._refresh_all(); self.status.set(f"Preset creado: {name}")
        if win: win.destroy()

    def duplicate_scene(self):
        name = simpledialog.askstring("Duplicar escena", "Nombre de la copia:", parent=self.root)
        if not name: return
        if name in self.data["scenes"]: messagebox.showerror("Escena existente", "Ya hay una escena con ese nombre."); return
        clone = json.loads(json.dumps(self.scene)); clone["name"] = name
        self.data["scenes"][name] = clone; self.data["selected_scene"] = name; save_profile(self.data); self._refresh_all()

    def scene_menu(self):
        menu = tk.Menu(self.root, tearoff=0); menu.add_command(label="Renombrar escena", command=self.rename_scene); menu.add_command(label="Eliminar escena", command=self.delete_scene); menu.add_separator(); menu.add_command(label="Exportar escena…", command=self.export_scene); menu.add_command(label="Importar escena…", command=self.import_scene); menu.tk_popup(self.root.winfo_pointerx(), self.root.winfo_pointery())

    def rename_scene(self):
        old = self.data["selected_scene"]; name = simpledialog.askstring("Renombrar escena", "Nuevo nombre:", initialvalue=old, parent=self.root)
        if not name or name == old: return
        if name in self.data["scenes"]: messagebox.showerror("Escena existente", "Ya hay una escena con ese nombre."); return
        scene = self.data["scenes"].pop(old); scene["name"] = name; self.data["scenes"][name] = scene; self.data["selected_scene"] = name; save_profile(self.data); self._refresh_all()

    def delete_scene(self):
        if len(self.data["scenes"]) < 2: messagebox.showinfo("Escena principal", "Debe quedar al menos una escena."); return
        name = self.data["selected_scene"]
        if messagebox.askyesno("Eliminar escena", f"¿Eliminar «{name}»?"):
            del self.data["scenes"][name]; self.data["selected_scene"] = next(iter(self.data["scenes"])); save_profile(self.data); self._refresh_all()

    def save_scene_link(self): self.scene["linked_app"] = self.link_entry.get().strip(); save_profile(self.data); self.status.set("Vínculo de aplicación guardado")
    def add_page(self):
        n = len(self.scene["pages"])+1; self.scene["pages"].append({"name": f"Page {n}", "keys": {str(i): key_default(i) for i in range(1, KEYS+1)}}); self.goto_page(n-1)
    def rename_page(self):
        page = self.page; name = simpledialog.askstring("Renombrar página", "Nombre:", initialvalue=page["name"], parent=self.root)
        if name: page["name"] = name; save_profile(self.data); self._refresh_all()
    def goto_page(self, n): self.scene["page"] = max(0, min(n, len(self.scene["pages"])-1)); save_profile(self.data); self._refresh_all()
    def change_page(self, delta): self.goto_page((self.scene["page"] + delta) % len(self.scene["pages"]))

    def export_scene(self):
        path = filedialog.asksaveasfilename(title="Exportar escena", defaultextension=".json", filetypes=[("Escena MiraBox", "*.json")])
        if path: Path(path).write_text(json.dumps(self.scene, ensure_ascii=False, indent=2), encoding="utf-8"); self.status.set("Escena exportada")
    def import_scene(self):
        path = filedialog.askopenfilename(title="Importar escena", filetypes=[("Escena MiraBox", "*.json")])
        if not path: return
        try:
            scene = json.loads(Path(path).read_text(encoding="utf-8")); name = scene.get("name", Path(path).stem)
            scene = normalize({"selected_scene": name, "scenes": {name: scene}})["scenes"][name]
            if name in self.data["scenes"]: name = name + " (importada)"; scene["name"] = name
            self.data["scenes"][name] = scene; self.data["selected_scene"] = name; save_profile(self.data); self._refresh_all()
        except Exception as exc: messagebox.showerror("No se pudo importar", str(exc))

    def _connect(self):
        try:
            from StreamDock.DeviceManager import DeviceManager
            if self.device:
                try: self.device.close()
                except Exception: pass
                self.device = None
            self.manager = DeviceManager()
            devices = self.manager.enumerate()
            device = next((d for d in devices if d.vendor_id == 0x5548 and d.product_id == 0x6670), None)
            if device is None: self.events.put(("status", "No se detectó HSV293S (5548:6670).")); return
            if not device.open(): raise RuntimeError("No se pudo abrir HID; comprueba permisos y cierra otra app del dispositivo.")
            device.init(); self.device = device
            # Register input handling immediately after init so image uploads
            # cannot delay or race the button reader.
            device.set_key_callback(self._key_event)
            device.set_brightness(int(self.data["settings"].get("brightness", 80)))
            self._upload_device_keys()
            self.events.put(("connected", f"Conectado · firmware {device.firmware_version or 'HSV293S'}"))
            logging.info("MiraBox connected; key callback registered")
        except Exception as exc: self.events.put(("status", str(exc)))

    def _key_event(self, device, event):
        try:
            logging.info("HID event type=%s key=%s state=%s", getattr(event.event_type, "name", event.event_type), getattr(event, "key", None), getattr(event, "state", None))
            if event.event_type.name == "BUTTON":
                device_key = int(event.key.value)
                key = DEVICE_TO_VISUAL_KEY.get(device_key)
                if key is None:
                    logging.warning("Ignoring unmapped physical key %s", device_key)
                    return
                now = time.monotonic()
                # MiraBox firmware on this unit reports the activation as
                # state=0. Other firmware reports a press/release pair. Accept
                # either edge, while suppressing the paired duplicate.
                if now - self._last_key_action.get(key, 0) >= 0.25:
                    self._last_key_action[key] = now
                    logging.info("Queueing physical key %s", key)
                    self.events.put(("run", key))
        except Exception as exc:
            logging.exception("Failed to decode key event")
            self.events.put(("status", f"Error al leer pulsación: {exc}"))

    def run_action(self, key):
        item = self.keys[str(key)]; kind, value = item.get("kind", "none"), item.get("value", "")
        try:
            logging.info("Run key=%s label=%r kind=%s", key, item.get("label", ""), kind)
            if kind == "app": subprocess.Popen(shlex.split(value), start_new_session=True)
            elif kind == "url": webbrowser.open(value)
            elif kind == "text": self._xdotool("type", "--clearmodifiers", "--", value)
            elif kind == "hotkey": self._xdotool("key", "--clearmodifiers", value)
            elif kind == "sequence":
                for step in [s.strip() for s in value.splitlines() if s.strip()]:
                    step_kind, _, step_value = step.partition(":")
                    self._run_step(step_kind.strip(), step_value.strip())
            elif kind == "page_prev": self.change_page(-1)
            elif kind == "page_next": self.change_page(1)
            elif kind == "page_go": self.goto_page(max(0, int(value or "1")-1))
            elif kind == "scene" and value in self.data["scenes"]: self.data["selected_scene"] = value; self._refresh_all()
            elif kind == "folder" and value in self.data["scenes"]: self.data["selected_scene"] = value; self.scene["page"] = 0; save_profile(self.data); self._refresh_all()
            elif kind == "back_scene" and value in self.data["scenes"]: self.data["selected_scene"] = value; save_profile(self.data); self._refresh_all()
            elif kind.startswith("media_"): self._media_action(kind)
            elif kind == "volume_up": self._audio_action("set-sink-volume", "@DEFAULT_AUDIO_SINK@", "5%+")
            elif kind == "volume_down": self._audio_action("set-sink-volume", "@DEFAULT_AUDIO_SINK@", "5%-")
            elif kind == "mute": self._audio_action("set-sink-mute", "@DEFAULT_AUDIO_SINK@", "toggle")
            elif kind == "mic_mute": self._audio_action("set-source-mute", "@DEFAULT_AUDIO_SOURCE@", "toggle")
            elif kind == "brightness_up": self.set_brightness(min(100, int(self.data["settings"].get("brightness", 80))+10))
            elif kind == "brightness_down": self.set_brightness(max(0, int(self.data["settings"].get("brightness", 80))-10))
            self.events.put(("action", f"Tecla {key} · {item.get('label', '')}"))
        except Exception as exc:
            logging.exception("Action failed for key %s", key)
            self.events.put(("status", f"No se pudo ejecutar tecla {key}: {exc}"))

    def _audio_action(self, operation, target, amount):
        wpctl = shutil.which("wpctl")
        if wpctl:
            subprocess.run([wpctl, operation, target, amount], check=True, timeout=5)
            return
        if os.environ.get("XDG_SESSION_TYPE") == "wayland":
            raise RuntimeError("No se encontró wpctl. Instala wireplumber para controlar audio en Wayland.")
        self._xdotool("key", {"set-sink-volume":"XF86AudioRaiseVolume", "set-sink-mute":"XF86AudioMute"}.get(operation, "XF86AudioMicMute"))

    def _media_action(self, kind):
        playerctl = shutil.which("playerctl")
        if playerctl:
            command = {"media_play":"play-pause", "media_next":"next", "media_prev":"previous"}[kind]
            subprocess.run([playerctl, command], check=True, timeout=5)
            return
        if os.environ.get("XDG_SESSION_TYPE") == "wayland":
            raise RuntimeError("No se encontró playerctl. Instálalo para usar controles multimedia en Wayland.")
        self._xdotool("key", {"media_play":"XF86AudioPlay", "media_next":"XF86AudioNext", "media_prev":"XF86AudioPrev"}[kind])

    def _run_step(self, kind, value):
        if kind == "app": subprocess.Popen(shlex.split(value), start_new_session=True)
        elif kind == "url": webbrowser.open(value)
        elif kind == "text": self._xdotool("type", "--clearmodifiers", "--", value)
        elif kind == "hotkey": self._xdotool("key", "--clearmodifiers", value)

    def _xdotool(self, *args):
        binary = shutil.which("xdotool")
        if not binary: raise RuntimeError("Instala xdotool para esta acción (sudo apt install xdotool).")
        subprocess.run([binary, *args], check=True, timeout=10)

    def set_brightness(self, n):
        n = max(0, min(100, int(n))); self.data["settings"]["brightness"] = n; save_profile(self.data)
        if self.device: self.device.set_brightness(n)
        self.status.set(f"Brillo de teclas: {n}%")

    def set_boot_logo(self):
        if not self.device:
            messagebox.showwarning("Dispositivo desconectado", "Conecta el MiraBox antes de cambiar el logo."); return
        path = filedialog.askopenfilename(title="Seleccionar logo de arranque", filetypes=[("Imágenes", "*.png *.jpg *.jpeg *.bmp"), ("Todos los archivos", "*.*")])
        if not path: return
        if messagebox.askyesno("Escribir logo en el MiraBox", "El logo se guarda en la memoria del dispositivo. Usa una imagen fija. ¿Continuar?"):
            try:
                self.device.set_touchscreen_image(path)
                self.status.set("Logo de arranque actualizado")
            except Exception as exc: messagebox.showerror("No se pudo actualizar", str(exc))

    def _check_app_scene(self):
        # X11 foreground-process detection; on Wayland, manual scene switching remains available.
        if shutil.which("xdotool") and shutil.which("ps"):
            try:
                pid = subprocess.check_output(["xdotool", "getwindowfocus", "getwindowpid"], stderr=subprocess.DEVNULL, timeout=2).decode().strip()
                proc = Path(f"/proc/{pid}/comm").read_text().strip().casefold()
                for name, scene in self.data["scenes"].items():
                    if scene.get("linked_app") and scene["linked_app"].casefold() in proc and name != self.data["selected_scene"]:
                        self.data["selected_scene"] = name; save_profile(self.data); self._refresh_all(); break
            except Exception: pass
        self.root.after(5000, self._check_app_scene)

    def open_settings(self):
        win = tk.Toplevel(self.root); win.title("StreamDock · Ajustes"); win.geometry("500x440"); win.configure(bg=PANEL); win.transient(self.root)
        tabs = ttk.Notebook(win); tabs.pack(fill="both", expand=True, padx=12, pady=12)
        general = tk.Frame(tabs, bg=PANEL, padx=18, pady=16); device = tk.Frame(tabs, bg=PANEL, padx=18, pady=16); style = tk.Frame(tabs, bg=PANEL, padx=18, pady=16)
        tabs.add(general, text="General"); tabs.add(device, text="Dispositivo"); tabs.add(style, text="Estilo")
        startup = tk.BooleanVar(value=self.data["settings"].get("start_on_login", False))
        minimized = tk.BooleanVar(value=self.data["settings"].get("start_minimized", False))
        for text, var in [("Iniciar al entrar en Ubuntu", startup), ("Iniciar minimizada", minimized)]: tk.Checkbutton(general, text=text, variable=var, bg=PANEL, fg=TEXT, selectcolor=PANEL2, activebackground=PANEL).pack(anchor="w", pady=8)
        self._label(general, "Carpeta de configuración", fg=SUBTLE).pack(anchor="w", pady=(18, 4)); self._label(general, str(CONFIG_DIR), fg=TEXT).pack(anchor="w")
        self._label(general, "Recursos de MiraBox Space se abren en el navegador.", fg=SUBTLE, wraplength=400, justify="left").pack(anchor="w", pady=16)
        general_actions = tk.Frame(general, bg=PANEL); general_actions.pack(anchor="w", pady=(6, 0))
        self.button(general_actions, "Restablecer escena", self.reset_scene).pack(side="left")
        self.button(general_actions, "Restablecer todo", self.reset_all).pack(side="left", padx=6)
        self.button(general_actions, "Abrir perfil", self.open_profile).pack(side="left")
        tk.Label(device, text=f"HSV293S · {self.device.firmware_version if self.device else 'No conectado'}", bg=PANEL, fg=TEXT, font=("DejaVu Sans", 11, "bold")).pack(anchor="w", pady=(0, 14))
        tk.Label(device, text=f"Número de serie: {self.device.serial_number if self.device else '—'}", bg=PANEL, fg=SUBTLE).pack(anchor="w", pady=(0, 10))
        tk.Label(device, text="Brillo LCD", bg=PANEL, fg=SUBTLE).pack(anchor="w")
        brightness = tk.IntVar(value=self.data["settings"].get("brightness", 80))
        tk.Scale(device, from_=0, to=100, orient="horizontal", variable=brightness, command=lambda n: self.set_brightness(int(float(n))), bg=PANEL, fg=TEXT, troughcolor=PANEL2, highlightthickness=0, length=400).pack(anchor="w")
        self.button(device, "Cambiar logo de arranque…", self.set_boot_logo).pack(anchor="w", pady=(6, 0))
        tk.Label(device, text="Este modelo no tiene panel táctil. El SDK no incluye\nactualización de firmware ni apagado temporizado.", bg=PANEL, fg=SUBTLE, justify="left").pack(anchor="w", pady=12)
        show_titles = tk.BooleanVar(value=self.data["settings"].get("show_titles", True))
        tk.Checkbutton(style, text="Mostrar títulos sobre iconos", variable=show_titles, bg=PANEL, fg=TEXT, selectcolor=PANEL2, activebackground=PANEL, command=lambda: self._set_setting("show_titles", show_titles.get())).pack(anchor="w", pady=8)
        tk.Label(style, text="Posición del título en las teclas", bg=PANEL, fg=SUBTLE).pack(anchor="w", pady=(12, 4))
        pos = tk.StringVar(value=self.data["settings"].get("title_position", "Bottom")); ttk.Combobox(style, textvariable=pos, values=["Top", "Bottom"], state="readonly").pack(anchor="w")
        tk.Label(style, text="Tamaño de letra", bg=PANEL, fg=SUBTLE).pack(anchor="w", pady=(12, 4))
        size = tk.IntVar(value=self.data["settings"].get("font_size", 11)); tk.Spinbox(style, from_=8, to=18, textvariable=size, width=6, command=lambda: self._set_setting("font_size", size.get())).pack(anchor="w")
        self.button(win, "Guardar ajustes", lambda: (self._set_setting("start_on_login", startup.get()), self._set_setting("start_minimized", minimized.get()), self._set_setting("title_position", pos.get()), self._set_setting("font_size", size.get()), self._set_autostart(startup.get()), win.destroy()), primary=True).pack(anchor="e", padx=14, pady=(0, 12))

    def _set_setting(self, name, value): self.data["settings"][name] = value; save_profile(self.data); self._refresh_keys()

    def open_profile(self):
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        subprocess.Popen(["xdg-open", str(CONFIG_DIR)])

    def reset_scene(self):
        name = self.data["selected_scene"]
        if not messagebox.askyesno("Restablecer escena", f"¿Borrar páginas y teclas de «{name}»?"): return
        old = self.scene
        fresh = blank_scene(name); fresh["linked_app"] = old.get("linked_app", ""); fresh["parent"] = old.get("parent", "")
        self.data["scenes"][name] = fresh; save_profile(self.data); self._refresh_all()

    def reset_all(self):
        if not messagebox.askyesno("Restablecer todo", "¿Borrar todas las escenas y configuraciones guardadas?"): return
        self.data = defaults(); self._set_autostart(False); save_profile(self.data); self._refresh_all()

    def _set_autostart(self, enabled):
        path = Path.home() / ".config" / "autostart" / "mirabox-control.desktop"
        if enabled:
            path.parent.mkdir(parents=True, exist_ok=True)
            command = shutil.which("mirabox-control") or f"{Path(__file__).resolve().parent}/.venv/bin/python {Path(__file__).resolve()}"
            path.write_text("[Desktop Entry]\\nType=Application\\nName=MiraBox Control\\nExec=" + command + "\\nX-GNOME-Autostart-enabled=true\\n", encoding="utf-8")
        else:
            path.unlink(missing_ok=True)

    def _drain_events(self):
        try:
            while True:
                kind, text = self.events.get_nowait()
                if kind != "run": self.status.set(text)
                if kind == "connected": self.connection_dot.configure(text="●  Conectado", fg="#77c77b")
                elif kind == "run": self.run_action(text)
                elif kind == "refresh": self._refresh_keys()
        except queue.Empty: pass
        self.root.after(120, self._drain_events)

    def close(self):
        try:
            if self.device: self.device.close()
        except Exception: pass
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    MiraBoxApp(root)
    root.mainloop()
