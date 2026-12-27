"""GNOME global keyboard shortcut management via Gio.Settings."""

from __future__ import annotations

import re
import shutil

from gi.repository import Gdk, Gio

from snaptext import LAUNCHER_PATH

MEDIA_KEYS_SCHEMA = "org.gnome.settings-daemon.plugins.media-keys"
CUSTOM_KEYBINDING_SCHEMA = "org.gnome.settings-daemon.plugins.media-keys.custom-keybinding"
SNAPTEXT_KEYBINDING_PATH = (
    "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/snaptext-capture/"
)
SNAPTEXT_KEYBINDING_NAME = "SnapText - Capturar texto (OCR)"

PRESET_SHORTCUTS: list[tuple[str, str]] = [
    ("<Super><Shift>t", "Recomendado"),
    ("<Control><Alt>o", "Clásico OCR"),
    ("<Control><Shift>x", "Rápido"),
    ("<Super><Alt>s", "Alternativo"),
]

_MODIFIER_KEYVALS = {
    Gdk.KEY_Shift_L,
    Gdk.KEY_Shift_R,
    Gdk.KEY_Control_L,
    Gdk.KEY_Control_R,
    Gdk.KEY_Alt_L,
    Gdk.KEY_Alt_R,
    Gdk.KEY_Meta_L,
    Gdk.KEY_Meta_R,
    Gdk.KEY_Super_L,
    Gdk.KEY_Super_R,
    Gdk.KEY_Hyper_L,
    Gdk.KEY_Hyper_R,
    Gdk.KEY_ISO_Level3_Shift,
    Gdk.KEY_Caps_Lock,
    Gdk.KEY_Num_Lock,
}

_MOD_TOKEN_RE = re.compile(r"<([^>]+)>")
_MOD_LABELS = {
    "super": "Super",
    "control": "Ctrl",
    "primary": "Ctrl",
    "ctrl": "Ctrl",
    "alt": "Alt",
    "mod1": "Alt",
    "shift": "Shift",
    "mod4": "Super",
}
_SPECIAL_KEY_LABELS = {
    "print": "ImprPant",
    "sys_req": "ImprPant",
    "space": "Espacio",
    "return": "Enter",
    "escape": "Esc",
    "backslash": "\\",
    "slash": "/",
    "comma": ",",
    "period": ".",
    "minus": "-",
    "plus": "+",
    "equal": "=",
}


def is_gnome_shortcut_supported() -> bool:
    """Return True if GNOME custom media-keys schemas are available."""
    try:
        source = Gio.SettingsSchemaSource.get_default()
        if source is None:
            return False
        parent = source.lookup(MEDIA_KEYS_SCHEMA, True)
        child = source.lookup(CUSTOM_KEYBINDING_SCHEMA, True)
        return parent is not None and child is not None
    except Exception:
        return False


def default_capture_command() -> str:
    if LAUNCHER_PATH.exists():
        return f"{LAUNCHER_PATH} --capture"
    found = shutil.which("snaptext")
    return f"{found or '/usr/bin/snaptext'} --capture"


def get_shortcut() -> str:
    """Return the currently configured GNOME accelerator for SnapText, or empty string."""
    if not is_gnome_shortcut_supported():
        return ""
    try:
        parent = Gio.Settings.new(MEDIA_KEYS_SCHEMA)
        paths = list(parent.get_strv("custom-keybindings"))
        if SNAPTEXT_KEYBINDING_PATH not in paths:
            return ""
        entry = Gio.Settings.new_with_path(CUSTOM_KEYBINDING_SCHEMA, SNAPTEXT_KEYBINDING_PATH)
        return entry.get_string("binding") or ""
    except Exception:
        return ""


def set_shortcut(binding: str, command: str | None = None) -> tuple[bool, str]:
    """Register or update SnapText's custom GNOME global shortcut."""
    if not is_gnome_shortcut_supported():
        return False, "Este entorno de escritorio no soporta atajos globales de GNOME."

    cleaned = (binding or "").strip()
    if not cleaned:
        return clear_shortcut()

    cmd = command or default_capture_command()
    try:
        parent = Gio.Settings.new(MEDIA_KEYS_SCHEMA)
        paths = list(parent.get_strv("custom-keybindings"))
        if SNAPTEXT_KEYBINDING_PATH not in paths:
            paths.append(SNAPTEXT_KEYBINDING_PATH)
            parent.set_strv("custom-keybindings", paths)

        entry = Gio.Settings.new_with_path(CUSTOM_KEYBINDING_SCHEMA, SNAPTEXT_KEYBINDING_PATH)
        entry.set_string("name", SNAPTEXT_KEYBINDING_NAME)
        entry.set_string("command", cmd)
        entry.set_string("binding", cleaned)
        Gio.Settings.sync()
        return True, f"Atajo guardado: {format_accel_label(cleaned)}"
    except Exception as exc:
        return False, f"No se pudo guardar el atajo: {exc}"


def clear_shortcut() -> tuple[bool, str]:
    """Remove SnapText's custom GNOME global shortcut without touching other entries."""
    if not is_gnome_shortcut_supported():
        return False, "Este entorno de escritorio no soporta atajos globales de GNOME."
    try:
        parent = Gio.Settings.new(MEDIA_KEYS_SCHEMA)
        paths = list(parent.get_strv("custom-keybindings"))
        updated = [p for p in paths if p != SNAPTEXT_KEYBINDING_PATH]
        if updated != paths:
            parent.set_strv("custom-keybindings", updated)

        entry = Gio.Settings.new_with_path(CUSTOM_KEYBINDING_SCHEMA, SNAPTEXT_KEYBINDING_PATH)
        entry.reset("name")
        entry.reset("command")
        entry.reset("binding")
        Gio.Settings.sync()
        return True, "Atajo global eliminado."
    except Exception as exc:
        return False, f"No se pudo eliminar el atajo: {exc}"


def gdk_event_to_gnome_accel(
    keyval: int,
    state: Gdk.ModifierType,
) -> tuple[str | None, str | None]:
    """Convert a GTK4 key press event to a GNOME accelerator string.

    Returns (accel, error_message):
      - (None, "cancel") when Escape is pressed without modifiers.
      - (None, None) when only a modifier key is pressed (keep waiting).
      - (None, "<reason>") when the combo is invalid (e.g., missing modifier).
      - (accel, None) when valid, e.g. ("<Super><Shift>t", None).
    """
    if keyval in _MODIFIER_KEYVALS:
        return None, None

    # Ignore lock states and keep meaningful modifiers only.
    ctrl = bool(state & Gdk.ModifierType.CONTROL_MASK)
    alt = bool(state & Gdk.ModifierType.ALT_MASK)
    shift = bool(state & Gdk.ModifierType.SHIFT_MASK)
    super_mod = bool(state & (Gdk.ModifierType.SUPER_MASK | Gdk.ModifierType.META_MASK))

    if keyval == Gdk.KEY_Escape and not (ctrl or alt or super_mod or shift):
        return None, "cancel"

    if not (ctrl or alt or super_mod):
        if keyval in (Gdk.KEY_Print, Gdk.KEY_Sys_Req):
            return None, "Usa al menos Ctrl, Alt o Super para evitar conflicto con ImprPant."
        return None, "Incluye al menos una tecla modificadora (Ctrl, Alt o Super)."

    key_name = Gdk.keyval_name(keyval)
    if not key_name:
        return None, "Tecla no reconocida."

    # Normalize single ASCII letters to lowercase (Shift is encoded separately).
    if len(key_name) == 1 and key_name.isalpha():
        key_name = key_name.lower()

    parts: list[str] = []
    if super_mod:
        parts.append("<Super>")
    if ctrl:
        parts.append("<Control>")
    if alt:
        parts.append("<Alt>")
    if shift:
        parts.append("<Shift>")
    parts.append(key_name)
    return "".join(parts), None


def format_accel_label(accel: str) -> str:
    """Format a GNOME accelerator like '<Super><Shift>t' into 'Super + Shift + T'."""
    if not accel:
        return "Sin atajo"

    mods = [_MOD_LABELS.get(m.lower(), m) for m in _MOD_TOKEN_RE.findall(accel)]
    key = _MOD_TOKEN_RE.sub("", accel).strip()
    if key:
        key_lower = key.lower()
        if key_lower in _SPECIAL_KEY_LABELS:
            key_label = _SPECIAL_KEY_LABELS[key_lower]
        elif len(key) == 1:
            key_label = key.upper()
        elif key_lower.startswith("f") and key_lower[1:].isdigit():
            key_label = key.upper()
        else:
            key_label = key
        mods.append(key_label)

    return " + ".join(mods) if mods else "Sin atajo"
