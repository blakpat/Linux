#!/usr/bin/env python3
"""Smart side-bar widget collectors, alert engine and Pillow renderer.

Zero extra external dependencies: uses only Python stdlib, PyGObject Gio/GLib
for UPower over D-Bus, and Pillow (bundled in vendor/ or .venv).
"""
from __future__ import annotations

import json
import logging
import math
import re
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from PIL import Image, ImageDraw

SIDE_SLOTS = 3
SIDE_SLOT_TO_DEVICE_KEY = (16, 17, 18)

SIDE_WIDGET_TYPES = [
    ("clock", "Reloj"),
    ("date", "Fecha"),
    ("cpu", "CPU"),
    ("ram", "RAM"),
    ("temp", "Temperatura"),
    ("disk", "Disco"),
    ("battery", "Batería"),
    ("peripheral_battery", "Batería periféricos"),
    ("weather", "Tiempo"),
    ("mic_audio", "Micrófono / Audio"),
    ("docker", "Docker"),
    ("network", "Red / VPN"),
    ("custom_cmd", "Comando"),
    ("scene", "Escena activa"),
    ("image", "Imagen"),
    ("none", "Vacío (negro)"),
]

SIDE_WIDGET_COLORS = [
    "#54a9e8",
    "#57e389",
    "#c061cb",
    "#f5c211",
    "#f66151",
    "#2ec27e",
    "#e4e6e8",
]

WIDGET_ICONS = {
    "clock": "preferences-system-time-symbolic",
    "date": "x-office-calendar-symbolic",
    "cpu": "utilities-system-monitor-symbolic",
    "ram": "drive-harddisk-solidstate-symbolic",
    "temp": "weather-clear-symbolic",
    "disk": "drive-harddisk-symbolic",
    "battery": "battery-good-symbolic",
    "peripheral_battery": "input-gaming-symbolic",
    "weather": "weather-few-clouds-symbolic",
    "mic_audio": "audio-input-microphone-symbolic",
    "docker": "network-server-symbolic",
    "network": "network-wired-symbolic",
    "custom_cmd": "utilities-terminal-symbolic",
    "scene": "view-grid-symbolic",
    "image": "image-x-generic-symbolic",
    "none": "list-add-symbolic",
}

WIDGET_ALERT_MODES = [
    ("traffic", "Semáforo de color"),
    ("blink", "Parpadeo de alerta"),
    ("both", "Semáforo + parpadeo"),
]

MIC_MODES = [
    ("mic", "Micrófono"),
    ("vol", "Volumen"),
]

NET_MODES = [
    ("speed", "Velocidad ↓ / ↑"),
    ("vpn", "Estado VPN"),
]

# Traffic-light colors
COLOR_OK = "#57e389"
COLOR_WARN = "#f5c211"
COLOR_ALERT = "#f66151"
COLOR_BLINK_BG = (192, 28, 40)       # #c01c28 high-contrast crimson
COLOR_BLINK_BORDER = (255, 123, 99)  # #ff7b63

WIDGET_ALERT_DEFAULTS = {
    "cpu":                {"supported": True,  "direction": "high",  "default": 85, "min": 10,  "max": 100, "unit": "%"},
    "ram":                {"supported": True,  "direction": "high",  "default": 85, "min": 10,  "max": 100, "unit": "%"},
    "temp":               {"supported": True,  "direction": "high",  "default": 80, "min": 30,  "max": 110, "unit": "°C"},
    "disk":               {"supported": True,  "direction": "high",  "default": 90, "min": 10,  "max": 100, "unit": "%"},
    "battery":            {"supported": True,  "direction": "low",   "default": 20, "min": 5,   "max": 95,  "unit": "%"},
    "peripheral_battery": {"supported": True,  "direction": "low",   "default": 20, "min": 5,   "max": 95,  "unit": "%"},
    "weather":            {"supported": True,  "direction": "high",  "default": 35, "min": -20, "max": 55,  "unit": "°C"},
    "mic_audio":          {"supported": True,  "direction": "state", "default": 0,  "min": 0,   "max": 100, "unit": ""},
    "docker":             {"supported": True,  "direction": "state", "default": 0,  "min": 0,   "max": 100, "unit": ""},
    "network":            {"supported": True,  "direction": "state", "default": 0,  "min": 0,   "max": 100, "unit": ""},
    "custom_cmd":         {"supported": True,  "direction": "state", "default": 0,  "min": 0,   "max": 100, "unit": ""},
    "clock":              {"supported": False, "direction": "none",  "default": 0,  "min": 0,   "max": 100, "unit": ""},
    "date":               {"supported": False, "direction": "none",  "default": 0,  "min": 0,   "max": 100, "unit": ""},
    "scene":              {"supported": False, "direction": "none",  "default": 0,  "min": 0,   "max": 100, "unit": ""},
    "image":              {"supported": False, "direction": "none",  "default": 0,  "min": 0,   "max": 100, "unit": ""},
    "none":               {"supported": False, "direction": "none",  "default": 0,  "min": 0,   "max": 100, "unit": ""},
}

_UPOWER_LEVEL_LABELS = {
    3: "LOW",
    4: "CRIT",
    6: "OK",
    7: "HIGH",
    8: "FULL",
}

_UPOWER_TYPE_HINTS = {
    2: "battery",
    3: "ups",
    5: "mouse",
    6: "keyboard",
    7: "phone",
    8: "media",
    9: "tablet",
    10: "computer",
    12: "gamepad",
    17: "headset",
    18: "headset",
    19: "headset",
}

_WEATHER_CACHE_LOCK = threading.Lock()
_WEATHER_CACHE = {}  # city_key -> {"ts": float, "ttl": float, "data": dict}

_DOCKER_CACHE_LOCK = threading.Lock()
_DOCKER_CACHE = {"ts": 0.0, "data": {"available": False, "running": 0, "total": 0, "stopped": 0, "unhealthy": 0}}

_NET_LOCK = threading.Lock()
_NET_PREV = None  # (monotonic_ts, rx_bytes, tx_bytes)

_CMD_CACHE_LOCK = threading.Lock()
_CMD_CACHE = {}  # (slot_key, cmd) -> {"ts": float, "data": dict}

_VPN_PREFIXES = ("wg", "tun", "tap", "tailscale", "nordlynx", "proton")
_IGNORED_NET_PREFIXES = ("lo", "docker", "br-", "veth")


def default_alert_threshold(wtype: str) -> int:
    meta = WIDGET_ALERT_DEFAULTS.get(wtype) or {}
    return int(meta.get("default", 80))


def _slot_base(wtype: str, color: str) -> dict:
    return {
        "type": wtype,
        "label": "",
        "color": color,
        "image": "",
        "device_id": "auto",
        "city": "",
        "lat": None,
        "lon": None,
        "mic_mode": "mic",
        "net_mode": "speed",
        "cmd": "",
        "interval": 10,
        "alert_enabled": False,
        "alert_threshold": default_alert_threshold(wtype),
        "alert_mode": "both",
        "alert_notify": False,
        "alert_wake": False,
        "alert_command": "",
    }


def default_side_widgets() -> dict:
    return {
        "1": _slot_base("clock", "#54a9e8"),
        "2": _slot_base("cpu", "#57e389"),
        "3": _slot_base("ram", "#c061cb"),
    }


def _safe_float_or_none(val):
    if val is None or val == "":
        return None
    try:
        f = float(val)
        return f if math.isfinite(f) else None
    except (TypeError, ValueError):
        return None


def _safe_int(val, fallback: int, lo: int, hi: int) -> int:
    try:
        n = int(round(float(val)))
    except (TypeError, ValueError):
        n = fallback
    return max(lo, min(hi, n))


def normalize_widget_cfg(entry, fallback_type: str = "clock", fallback_color: str = "#54a9e8") -> dict:
    """Normalize a single widget configuration dict (for side slots OR main keys)."""
    valid_types = {t for t, _l in SIDE_WIDGET_TYPES}
    valid_modes = {m for m, _l in WIDGET_ALERT_MODES}
    valid_mic = {m for m, _l in MIC_MODES}
    valid_net = {m for m, _l in NET_MODES}
    src = entry if isinstance(entry, dict) else {}
    ft = str(fallback_type or "clock").strip().lower()
    if ft not in valid_types:
        ft = "none"
    base = _slot_base(ft, fallback_color if re.fullmatch(r"#[0-9a-fA-F]{6}", str(fallback_color or "")) else "#54a9e8")
    if isinstance(entry, dict):
        wtype = str(src.get("type") or base["type"]).strip().lower()
        base["type"] = wtype if wtype in valid_types else "none"
        base["label"] = str(src.get("label") or "").strip()[:14]
        col = str(src.get("color") or base["color"]).strip()
        base["color"] = col if re.fullmatch(r"#[0-9a-fA-F]{6}", col) else base["color"]
        base["image"] = str(src.get("image") or "").strip()
        base["device_id"] = str(src.get("device_id") or "auto").strip() or "auto"
        base["city"] = str(src.get("city") or "").strip()[:60]
        base["lat"] = _safe_float_or_none(src.get("lat"))
        base["lon"] = _safe_float_or_none(src.get("lon"))
        mic_mode = str(src.get("mic_mode") or "mic").strip().lower()
        base["mic_mode"] = mic_mode if mic_mode in valid_mic else "mic"
        net_mode = str(src.get("net_mode") or "speed").strip().lower()
        base["net_mode"] = net_mode if net_mode in valid_net else "speed"
        base["cmd"] = str(src.get("cmd") or "").strip()[:300]
        base["interval"] = _safe_int(src.get("interval", 10), 10, 2, 3600)
        base["alert_enabled"] = bool(src.get("alert_enabled", False))
        meta = WIDGET_ALERT_DEFAULTS.get(base["type"]) or {}
        t_min = int(meta.get("min", -100))
        t_max = int(meta.get("max", 100))
        t_def = int(meta.get("default", 80))
        base["alert_threshold"] = _safe_int(src.get("alert_threshold", t_def), t_def, t_min, t_max)
        mode = str(src.get("alert_mode") or "both").strip().lower()
        base["alert_mode"] = mode if mode in valid_modes else "both"
        base["alert_notify"] = bool(src.get("alert_notify", False))
        base["alert_wake"] = bool(src.get("alert_wake", False))
        base["alert_command"] = str(src.get("alert_command") or "").strip()[:300]
    return base


def normalize_side_widgets(raw) -> dict:
    defaults_map = default_side_widgets()
    out = {}
    src = raw if isinstance(raw, dict) else {}
    for idx in range(1, SIDE_SLOTS + 1):
        k = str(idx)
        d = defaults_map[k]
        out[k] = normalize_widget_cfg(src.get(k), fallback_type=d["type"], fallback_color=d["color"])
    return out


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _hex_rgb(color_str, fallback=(0x54, 0xA9, 0xE8)):
    s = str(color_str or "").strip()
    if re.fullmatch(r"#[0-9a-fA-F]{6}", s):
        return (int(s[1:3], 16), int(s[3:5], 16), int(s[5:7], 16))
    return fallback


def _short_device_name(name: str, icon_hint: str = "") -> str:
    clean = str(name or "").strip()
    low = clean.lower()
    if "keyboard" in low or icon_hint == "keyboard":
        if "wireless keyboard" in low or len(clean) > 10:
            return "TECLADO"
    if "mouse" in low or icon_hint == "mouse":
        m = re.match(r"([A-Za-z0-9\-]+)", clean)
        if m and any(ch.isdigit() for ch in m.group(1)):
            return m.group(1).upper()[:8]
        return "RATÓN"
    if icon_hint == "headset":
        m = re.match(r"([A-Za-z0-9\-]+)", clean)
        if m and len(m.group(1)) <= 8:
            return m.group(1).upper()
        return "AUDIO"
    if icon_hint == "gamepad":
        return "MANDO"
    if not clean:
        return "DEV"
    tok = clean.split()[0]
    return tok.upper()[:8]


def format_rate(bps: float) -> str:
    val = max(0.0, float(bps or 0.0))
    if val >= 1_000_000_000:
        return f"{val / 1_000_000_000:.1f}G"
    if val >= 1_000_000:
        s = f"{val / 1_000_000:.1f}"
        return f"{int(round(val / 1_000_000))}M" if val >= 10_000_000 else f"{s}M"
    if val >= 1_000:
        return f"{int(round(val / 1_000))}K"
    return f"{int(round(val))}B"


# ---------------------------------------------------------------------------
# Thread-safe Data Collectors
# ---------------------------------------------------------------------------

def _list_sysfs_peripherals() -> list[dict]:
    items = []
    ps_root = Path("/sys/class/power_supply")
    if not ps_root.is_dir():
        return items
    for entry in sorted(ps_root.iterdir()):
        try:
            scope = (entry / "scope").read_text(encoding="utf-8").strip() if (entry / "scope").is_file() else ""
            if scope.lower() != "device":
                continue
            cap_file = entry / "capacity"
            if not cap_file.is_file():
                continue
            pct = max(0, min(100, int(cap_file.read_text(encoding="utf-8").strip())))
            name = (entry / "model_name").read_text(encoding="utf-8").strip() if (entry / "model_name").is_file() else entry.name
            status = (entry / "status").read_text(encoding="utf-8").strip().lower() if (entry / "status").is_file() else ""
            hint = "mouse" if "mouse" in name.lower() else ("keyboard" if "keyboard" in name.lower() else ("headset" if "head" in name.lower() else "device"))
            items.append({
                "id": str(entry),
                "name": name or entry.name,
                "short_name": _short_device_name(name, hint),
                "percentage": pct,
                "level": 1,
                "level_label": "",
                "state": 1 if status == "charging" else (4 if status == "full" else 2),
                "charging": status in ("charging", "full"),
                "icon_hint": hint,
                "low": pct <= 20,
            })
        except Exception:
            continue
    items.sort(key=lambda d: (d["percentage"], d["name"].lower()))
    return items


def list_upower_peripherals() -> list[dict]:
    """List connected wireless/Bluetooth/USB peripherals from UPower via Gio.DBus."""
    try:
        from gi.repository import Gio, GLib

        bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
        res = bus.call_sync(
            "org.freedesktop.UPower",
            "/org/freedesktop/UPower",
            "org.freedesktop.UPower",
            "EnumerateDevices",
            None,
            None,
            Gio.DBusCallFlags.NONE,
            1500,
            None,
        )
        paths = res.unpack()[0]
        items = []
        for path in paths:
            if not path or "DisplayDevice" in path or "line_power_" in path:
                continue
            try:
                props_v = bus.call_sync(
                    "org.freedesktop.UPower",
                    path,
                    "org.freedesktop.DBus.Properties",
                    "GetAll",
                    GLib.Variant("(s)", ("org.freedesktop.UPower.Device",)),
                    None,
                    Gio.DBusCallFlags.NONE,
                    1500,
                    None,
                )
                props = props_v.unpack()[0]
            except Exception:
                continue
            dtype = int(props.get("Type", 0) or 0)
            power_supply = bool(props.get("PowerSupply", False))
            present = bool(props.get("IsPresent", True))
            if dtype == 1 or power_supply or not present:
                continue
            model = str(props.get("Model") or "").strip()
            native = str(props.get("NativePath") or "").strip()
            pct_raw = props.get("Percentage", 0.0)
            pct = max(0, min(100, int(round(float(pct_raw or 0.0)))))
            level = int(props.get("BatteryLevel", 1) or 1)
            state = int(props.get("State", 0) or 0)
            hint = _UPOWER_TYPE_HINTS.get(dtype, "device")
            name = model or native or path.rsplit("/", 1)[-1]
            level_label = _UPOWER_LEVEL_LABELS.get(level, "")
            is_low = level in (3, 4) or (level not in (6, 7, 8) and pct <= 20)
            items.append({
                "id": path,
                "name": name,
                "short_name": _short_device_name(name, hint),
                "percentage": pct,
                "level": level,
                "level_label": level_label,
                "state": state,
                "charging": state == 1,
                "icon_hint": hint,
                "low": is_low,
            })
        items.sort(key=lambda d: (0 if d["low"] else 1, d["percentage"], d["name"].lower()))
        return items
    except Exception as exc:
        logging.debug("UPower query unavailable, falling back to sysfs: %s", exc)
        return _list_sysfs_peripherals()


def _http_get_json(url: str, timeout: float = 5.0) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "MiraBox-Control/0.6"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_weather(city: str, cached_lat=None, cached_lon=None, force: bool = False) -> dict:
    """Fetch current weather from Open-Meteo (free, no API key) with 15-min TTL cache."""
    city_clean = str(city or "").strip()
    if not city_clean:
        return {"ok": False, "city": "", "city_resolved": "", "temp": None, "code": 0, "is_day": 1, "rain_prob": None, "lat": None, "lon": None, "error": "empty"}

    cache_key = city_clean.lower()
    now = time.monotonic()
    if not force:
        with _WEATHER_CACHE_LOCK:
            hit = _WEATHER_CACHE.get(cache_key)
            if hit and (now - hit["ts"]) < hit["ttl"]:
                return dict(hit["data"])

    lat = _safe_float_or_none(cached_lat)
    lon = _safe_float_or_none(cached_lon)
    resolved = city_clean

    try:
        if lat is None or lon is None:
            q = urllib.parse.urlencode({"name": city_clean, "count": 1, "language": "es", "format": "json"})
            geo = _http_get_json(f"https://geocoding-api.open-meteo.com/v1/search?{q}", timeout=5.0)
            results = geo.get("results") or []
            if not results:
                out = {"ok": False, "city": city_clean, "city_resolved": "", "temp": None, "code": 0, "is_day": 1, "rain_prob": None, "lat": None, "lon": None, "error": "not_found"}
                with _WEATHER_CACHE_LOCK:
                    _WEATHER_CACHE[cache_key] = {"ts": now, "ttl": 120.0, "data": out}
                return dict(out)
            best = results[0]
            lat = float(best["latitude"])
            lon = float(best["longitude"])
            resolved = str(best.get("name") or city_clean)

        fq = urllib.parse.urlencode({
            "latitude": f"{lat:.4f}",
            "longitude": f"{lon:.4f}",
            "current": "temperature_2m,weather_code,is_day,precipitation_probability",
        })
        data = _http_get_json(f"https://api.open-meteo.com/v1/forecast?{fq}", timeout=5.0)
        cur = data.get("current") or {}
        temp_val = _safe_float_or_none(cur.get("temperature_2m"))
        rain_val = _safe_float_or_none(cur.get("precipitation_probability"))
        out = {
            "ok": temp_val is not None,
            "city": city_clean,
            "city_resolved": resolved,
            "temp": int(round(temp_val)) if temp_val is not None else None,
            "code": int(cur.get("weather_code", 0) or 0),
            "is_day": int(cur.get("is_day", 1) if cur.get("is_day") is not None else 1),
            "rain_prob": int(round(rain_val)) if rain_val is not None else None,
            "lat": lat,
            "lon": lon,
            "error": "" if temp_val is not None else "no_data",
        }
        with _WEATHER_CACHE_LOCK:
            _WEATHER_CACHE[cache_key] = {"ts": now, "ttl": 900.0, "data": out}
        return dict(out)
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, KeyError) as exc:
        out = {"ok": False, "city": city_clean, "city_resolved": resolved, "temp": None, "code": 0, "is_day": 1, "rain_prob": None, "lat": lat, "lon": lon, "error": str(exc)[:80]}
        with _WEATHER_CACHE_LOCK:
            _WEATHER_CACHE[cache_key] = {"ts": now, "ttl": 120.0, "data": out}
        return dict(out)


def _parse_wpctl_volume(output: str):
    txt = str(output or "")
    m = re.search(r"Volume:\s*([0-9]+(?:\.[0-9]+)?)", txt)
    vol = int(round(float(m.group(1)) * 100)) if m else 0
    muted = "[MUTED]" in txt.upper()
    return max(0, min(150, vol)), muted


def read_mic_audio() -> dict:
    """Read default microphone & speaker state via PipeWire wpctl (or pactl fallback)."""
    out = {"ok": False, "mic_muted": False, "mic_vol": 0, "vol": 0, "muted": False}
    wpctl = shutil.which("wpctl")
    if wpctl:
        try:
            r_src = subprocess.run([wpctl, "get-volume", "@DEFAULT_AUDIO_SOURCE@"], capture_output=True, text=True, timeout=1.5)
            r_snk = subprocess.run([wpctl, "get-volume", "@DEFAULT_AUDIO_SINK@"], capture_output=True, text=True, timeout=1.5)
            if r_src.returncode == 0:
                out["mic_vol"], out["mic_muted"] = _parse_wpctl_volume(r_src.stdout)
                out["ok"] = True
            if r_snk.returncode == 0:
                out["vol"], out["muted"] = _parse_wpctl_volume(r_snk.stdout)
                out["ok"] = True
            return out
        except Exception:
            pass
    pactl = shutil.which("pactl")
    if pactl:
        try:
            r_sm = subprocess.run([pactl, "get-source-mute", "@DEFAULT_SOURCE@"], capture_output=True, text=True, timeout=1.5)
            r_sv = subprocess.run([pactl, "get-source-volume", "@DEFAULT_SOURCE@"], capture_output=True, text=True, timeout=1.5)
            r_km = subprocess.run([pactl, "get-sink-mute", "@DEFAULT_SINK@"], capture_output=True, text=True, timeout=1.5)
            r_kv = subprocess.run([pactl, "get-sink-volume", "@DEFAULT_SINK@"], capture_output=True, text=True, timeout=1.5)
            if r_sm.returncode == 0:
                out["mic_muted"] = "yes" in r_sm.stdout.lower()
                out["ok"] = True
            if r_sv.returncode == 0:
                m = re.search(r"(\d+)%", r_sv.stdout)
                if m:
                    out["mic_vol"] = int(m.group(1))
            if r_km.returncode == 0:
                out["muted"] = "yes" in r_km.stdout.lower()
                out["ok"] = True
            if r_kv.returncode == 0:
                m = re.search(r"(\d+)%", r_kv.stdout)
                if m:
                    out["vol"] = int(m.group(1))
        except Exception:
            pass
    return out


def read_docker_status(force: bool = False) -> dict:
    """Poll Docker container states (throttled every 10s, graceful when absent)."""
    now = time.monotonic()
    with _DOCKER_CACHE_LOCK:
        if not force and (now - _DOCKER_CACHE["ts"]) < 10.0 and _DOCKER_CACHE["ts"] > 0:
            return dict(_DOCKER_CACHE["data"])

    data = {"available": False, "running": 0, "total": 0, "stopped": 0, "unhealthy": 0}
    docker = shutil.which("docker")
    if docker:
        try:
            r = subprocess.run(
                [docker, "ps", "-a", "--format", "{{.State}}|{{.Status}}"],
                capture_output=True,
                text=True,
                timeout=2.5,
            )
            if r.returncode == 0:
                data["available"] = True
                for line in r.stdout.splitlines():
                    line = line.strip()
                    if not line:
                        continue
                    parts = line.split("|", 1)
                    state = parts[0].strip().lower()
                    status = parts[1].strip().lower() if len(parts) > 1 else ""
                    data["total"] += 1
                    if state == "running":
                        data["running"] += 1
                        if "unhealthy" in status:
                            data["unhealthy"] += 1
                    else:
                        data["stopped"] += 1
        except Exception:
            pass

    with _DOCKER_CACHE_LOCK:
        _DOCKER_CACHE["ts"] = now
        _DOCKER_CACHE["data"] = dict(data)
    return data


def read_network_stats() -> dict:
    """Read /proc/net/dev RX/TX throughput delta + active VPN/Tailscale interfaces."""
    global _NET_PREV
    rx_total = 0
    tx_total = 0
    try:
        lines = Path("/proc/net/dev").read_text(encoding="utf-8").splitlines()[2:]
        for line in lines:
            if ":" not in line:
                continue
            iface, rest = line.split(":", 1)
            iface = iface.strip()
            if iface.startswith(_IGNORED_NET_PREFIXES):
                continue
            cols = rest.split()
            if len(cols) >= 9:
                rx_total += int(cols[0])
                tx_total += int(cols[8])
    except Exception:
        pass

    now = time.monotonic()
    rx_bps = 0.0
    tx_bps = 0.0
    with _NET_LOCK:
        if _NET_PREV is not None:
            prev_ts, prev_rx, prev_tx = _NET_PREV
            dt = now - prev_ts
            if dt > 0.05:
                rx_bps = max(0.0, (rx_total - prev_rx) / dt)
                tx_bps = max(0.0, (tx_total - prev_tx) / dt)
        _NET_PREV = (now, rx_total, tx_total)

    vpn_ifaces = []
    net_dir = Path("/sys/class/net")
    if net_dir.is_dir():
        for iface_dir in sorted(net_dir.iterdir()):
            name = iface_dir.name
            if not name.startswith(_VPN_PREFIXES):
                continue
            try:
                oper = (iface_dir / "operstate").read_text(encoding="utf-8").strip().lower() if (iface_dir / "operstate").is_file() else ""
                carrier = (iface_dir / "carrier").read_text(encoding="utf-8").strip() if (iface_dir / "carrier").is_file() else "1"
                if oper in ("up", "unknown") and carrier != "0":
                    vpn_ifaces.append(name)
            except Exception:
                continue

    return {
        "rx_bps": rx_bps,
        "tx_bps": tx_bps,
        "vpn_active": bool(vpn_ifaces),
        "vpn_iface": vpn_ifaces[0] if vpn_ifaces else "",
    }


def _sanitize_cmd_line(line: str, limit: int = 12) -> str:
    return re.sub(r"\s+", " ", str(line or "").strip())[:limit]


def run_custom_widget_cmd(slot_key: str, cmd: str, interval_s: int = 10, force: bool = False) -> dict:
    """Execute a custom shell command with caching and a strict 3s timeout."""
    cmd_clean = str(cmd or "").strip()
    if not cmd_clean:
        return {"ok": False, "exit_code": -1, "line1": "—", "line2": ""}
    ttl = max(2.0, float(interval_s or 10))
    cache_key = (str(slot_key), cmd_clean)
    now = time.monotonic()
    if not force:
        with _CMD_CACHE_LOCK:
            hit = _CMD_CACHE.get(cache_key)
            if hit and (now - hit["ts"]) < ttl:
                return dict(hit["data"])

    try:
        r = subprocess.run(
            ["sh", "-c", cmd_clean],
            capture_output=True,
            text=True,
            timeout=3.0,
        )
        lines = [ln for ln in (r.stdout or "").splitlines() if ln.strip()]
        if not lines and r.returncode != 0:
            lines = [f"ERR {r.returncode}"]
        out = {
            "ok": r.returncode == 0,
            "exit_code": r.returncode,
            "line1": _sanitize_cmd_line(lines[0], 10) if lines else "OK",
            "line2": _sanitize_cmd_line(lines[1], 12) if len(lines) > 1 else "",
        }
    except subprocess.TimeoutExpired:
        out = {"ok": False, "exit_code": 124, "line1": "TIMEOUT", "line2": ""}
    except Exception:
        out = {"ok": False, "exit_code": -1, "line1": "ERROR", "line2": ""}

    with _CMD_CACHE_LOCK:
        _CMD_CACHE[cache_key] = {"ts": now, "data": dict(out)}
    return out


class WidgetCollector:
    """Background-safe aggregator keeping the latest snapshot for all side widgets."""

    def __init__(self):
        self._lock = threading.Lock()
        self._snapshot = {
            "metrics": {"cpu": 0, "ram": 0, "temp": None, "disk": 0, "battery": None, "charging": False},
            "peripherals": [],
            "weather": {},  # city_lower -> dict
            "audio": {"ok": False, "mic_muted": False, "mic_vol": 0, "vol": 0, "muted": False},
            "docker": {"available": False, "running": 0, "total": 0, "stopped": 0, "unhealthy": 0},
            "network": {"rx_bps": 0.0, "tx_bps": 0.0, "vpn_active": False, "vpn_iface": ""},
            "custom": {},  # slot_key -> dict
        }

    def collect_for_config(self, side_cfg: dict, base_metrics_fn, force_weather: bool = False) -> dict:
        types = {cfg.get("type") for cfg in (side_cfg or {}).values() if isinstance(cfg, dict)}
        metrics = base_metrics_fn() if base_metrics_fn else {}

        updates = {"metrics": metrics}
        if "peripheral_battery" in types:
            updates["peripherals"] = list_upower_peripherals()
        if "mic_audio" in types:
            updates["audio"] = read_mic_audio()
        if "docker" in types:
            updates["docker"] = read_docker_status()
        if "network" in types:
            updates["network"] = read_network_stats()

        weather_updates = {}
        custom_updates = {}
        for slot_key, cfg in (side_cfg or {}).items():
            if not isinstance(cfg, dict):
                continue
            wtype = cfg.get("type")
            if wtype == "weather":
                city = str(cfg.get("city") or "").strip()
                if city:
                    w = fetch_weather(city, cfg.get("lat"), cfg.get("lon"), force=force_weather)
                    weather_updates[city.lower()] = w
            elif wtype == "custom_cmd":
                cmd = str(cfg.get("cmd") or "").strip()
                if cmd:
                    custom_updates[str(slot_key)] = run_custom_widget_cmd(slot_key, cmd, cfg.get("interval", 10))

        with self._lock:
            self._snapshot["metrics"] = metrics
            if "peripherals" in updates:
                self._snapshot["peripherals"] = updates["peripherals"]
            if "audio" in updates:
                self._snapshot["audio"] = updates["audio"]
            if "docker" in updates:
                self._snapshot["docker"] = updates["docker"]
            if "network" in updates:
                self._snapshot["network"] = updates["network"]
            if weather_updates:
                self._snapshot["weather"].update(weather_updates)
            if custom_updates:
                self._snapshot["custom"].update(custom_updates)
            return self._copy_unlocked()

    def _copy_unlocked(self) -> dict:
        return {
            "metrics": dict(self._snapshot["metrics"]),
            "peripherals": list(self._snapshot["peripherals"]),
            "weather": dict(self._snapshot["weather"]),
            "audio": dict(self._snapshot["audio"]),
            "docker": dict(self._snapshot["docker"]),
            "network": dict(self._snapshot["network"]),
            "custom": dict(self._snapshot["custom"]),
        }

    def get_snapshot(self) -> dict:
        with self._lock:
            return self._copy_unlocked()


# ---------------------------------------------------------------------------
# Trigger / Alert Engine & Hysteresis
# ---------------------------------------------------------------------------

def select_peripheral(wcfg: dict, peripherals: list[dict] | None):
    items = list(peripherals or [])
    if not items:
        return None
    dev_id = str(wcfg.get("device_id") or "auto").strip()
    if dev_id and dev_id != "auto":
        for d in items:
            if d.get("id") == dev_id:
                return d
        return None
    # Auto: prefer low-battery items, otherwise lowest percentage
    return items[0]


def _traffic_high(val: float, threshold: float, warn_ratio: float = 0.78) -> str:
    if val >= threshold:
        return COLOR_ALERT
    if val >= threshold * warn_ratio:
        return COLOR_WARN
    return COLOR_OK


def _traffic_low(val: float, threshold: float, warn_margin: float = 20.0) -> str:
    if val <= threshold:
        return COLOR_ALERT
    if val <= threshold + warn_margin:
        return COLOR_WARN
    return COLOR_OK


def evaluate_widget_alert(wcfg: dict, snapshot: dict | None, slot_key: str = "") -> dict:
    """Evaluate threshold/state alert and optional traffic-light color for one slot."""
    res = {"is_alert": False, "severity": "ok", "traffic_color": None, "summary": ""}
    if not wcfg or not wcfg.get("alert_enabled"):
        return res
    wtype = wcfg.get("type", "none")
    meta = WIDGET_ALERT_DEFAULTS.get(wtype) or {}
    if not meta.get("supported"):
        return res

    snap = snapshot or {}
    metrics = snap.get("metrics") or {}
    mode = wcfg.get("alert_mode", "both")
    threshold = float(wcfg.get("alert_threshold", meta.get("default", 80)))
    use_traffic = mode in ("traffic", "both")

    color = None
    is_alert = False
    summary = ""

    if wtype in ("cpu", "ram", "disk"):
        val = metrics.get(wtype)
        if val is not None:
            v = float(val)
            color = _traffic_high(v, threshold, warn_ratio=0.75)
            is_alert = v >= threshold
            if is_alert:
                summary = f"{wtype.upper()} {int(round(v))}% (≥ {int(round(threshold))}%)"
    elif wtype == "temp":
        val = metrics.get("temp")
        if val is not None:
            v = float(val)
            color = _traffic_high(v, threshold, warn_ratio=0.82)
            is_alert = v >= threshold
            if is_alert:
                summary = f"Temp {int(round(v))}°C (≥ {int(round(threshold))}°C)"
    elif wtype == "battery":
        val = metrics.get("battery")
        if val is not None and not metrics.get("charging"):
            v = float(val)
            color = _traffic_low(v, threshold, warn_margin=20.0)
            is_alert = v <= threshold
            if is_alert:
                summary = f"Batería {int(round(v))}% (≤ {int(round(threshold))}%)"
        elif val is not None:
            color = COLOR_OK
    elif wtype == "peripheral_battery":
        dev = select_peripheral(wcfg, snap.get("peripherals"))
        if dev is not None:
            v = float(dev.get("percentage", 100))
            lvl = int(dev.get("level", 1))
            if dev.get("charging"):
                color = COLOR_OK
            elif lvl in (3, 4):
                color = COLOR_ALERT
                is_alert = True
                summary = f"{dev.get('name', 'Periférico')}: batería baja ({int(round(v))}%)"
            else:
                color = _traffic_low(v, threshold, warn_margin=20.0)
                is_alert = v <= threshold
                if is_alert:
                    summary = f"{dev.get('name', 'Periférico')}: {int(round(v))}% (≤ {int(round(threshold))}%)"
    elif wtype == "weather":
        city_key = str(wcfg.get("city") or "").strip().lower()
        wd = (snap.get("weather") or {}).get(city_key) or {}
        if wd.get("ok") and wd.get("temp") is not None:
            v = float(wd["temp"])
            color = _traffic_high(v, threshold, warn_ratio=0.85)
            is_alert = v >= threshold
            if is_alert:
                summary = f"{wd.get('city_resolved') or city_key}: {int(round(v))}°C (≥ {int(round(threshold))}°C)"
    elif wtype == "mic_audio":
        aud = snap.get("audio") or {}
        if aud.get("ok"):
            is_muted = bool(aud.get("muted")) if wcfg.get("mic_mode") == "vol" else bool(aud.get("mic_muted"))
            is_alert = is_muted
            color = COLOR_ALERT if is_muted else COLOR_OK
            if is_alert:
                summary = "Audio silenciado" if wcfg.get("mic_mode") == "vol" else "Micrófono silenciado"
    elif wtype == "docker":
        dk = snap.get("docker") or {}
        if dk.get("available"):
            bad = int(dk.get("unhealthy", 0)) + int(dk.get("stopped", 0))
            is_alert = bad > 0
            color = COLOR_ALERT if dk.get("unhealthy", 0) > 0 else (COLOR_WARN if dk.get("stopped", 0) > 0 else COLOR_OK)
            if is_alert:
                summary = f"Docker: {dk.get('unhealthy', 0)} unhealthy, {dk.get('stopped', 0)} stopped"
    elif wtype == "network":
        if wcfg.get("net_mode") == "vpn":
            net = snap.get("network") or {}
            is_alert = not bool(net.get("vpn_active"))
            color = COLOR_ALERT if is_alert else COLOR_OK
            if is_alert:
                summary = "VPN desconectada"
    elif wtype == "custom_cmd":
        cd = (snap.get("custom") or {}).get(str(slot_key)) or {}
        if cd:
            rc = int(cd.get("exit_code", 0))
            is_alert = rc != 0
            color = COLOR_ALERT if is_alert else COLOR_OK
            if is_alert:
                summary = f"Comando falló (exit {rc})"

    res["is_alert"] = is_alert
    res["severity"] = "alert" if is_alert else ("warn" if color == COLOR_WARN else "ok")
    res["traffic_color"] = color if use_traffic else None
    res["summary"] = summary
    return res


class AlertTracker:
    """Edge-triggered hysteresis tracker so alerts notify/wake once per crossing."""

    def __init__(self):
        self._active = {}

    def update(self, slot, is_alert: bool):
        key = str(slot)
        prev = bool(self._active.get(key, False))
        cur = bool(is_alert)
        self._active[key] = cur
        if cur and not prev:
            return "triggered"
        if not cur and prev:
            return "cleared"
        return None

    def reset(self, slot):
        self._active.pop(str(slot), None)


# ---------------------------------------------------------------------------
# Signature & Pillow Renderer (80x80 default, supersampled)
# ---------------------------------------------------------------------------

def _snapshot_from_legacy(snapshot, metrics):
    if snapshot is not None:
        return snapshot
    return {
        "metrics": metrics or {},
        "peripherals": [],
        "weather": {},
        "audio": {},
        "docker": {},
        "network": {},
        "custom": {},
    }


def side_widget_signature(
    widget_cfg: dict,
    snapshot: dict | None = None,
    scene_name: str = "",
    page_num: int = 1,
    blink_phase: bool = False,
    alert_eval: dict | None = None,
    *,
    slot_key: str = "",
    metrics: dict | None = None,
):
    """Hashable state tuple so unchanged widgets do not trigger USB writes."""
    snap = _snapshot_from_legacy(snapshot, metrics)
    m = snap.get("metrics") or {}
    wtype = widget_cfg.get("type", "none")
    lbl = widget_cfg.get("label", "")
    col = widget_cfg.get("color", "#54a9e8")
    t_col = (alert_eval or {}).get("traffic_color") or ""
    blink_on = bool(blink_phase) if ((alert_eval or {}).get("is_alert") and widget_cfg.get("alert_mode") in ("blink", "both")) else False
    common = (wtype, lbl, col, t_col, blink_on)

    now = time.localtime()
    if wtype == "clock":
        return (*common, now.tm_hour, now.tm_min)
    if wtype == "date":
        return (*common, now.tm_year, now.tm_mon, now.tm_mday)
    if wtype == "cpu":
        return (*common, m.get("cpu", 0))
    if wtype == "ram":
        return (*common, m.get("ram", 0))
    if wtype == "temp":
        return (*common, m.get("temp"))
    if wtype == "disk":
        return (*common, m.get("disk", 0))
    if wtype == "battery":
        return (*common, m.get("battery"), m.get("charging"))
    if wtype == "peripheral_battery":
        dev = select_peripheral(widget_cfg, snap.get("peripherals"))
        if dev is None:
            return (*common, None)
        return (*common, dev.get("id"), dev.get("percentage"), dev.get("level"), dev.get("charging"))
    if wtype == "weather":
        city_key = str(widget_cfg.get("city") or "").strip().lower()
        wd = (snap.get("weather") or {}).get(city_key) or {}
        return (*common, city_key, wd.get("ok"), wd.get("temp"), wd.get("code"), wd.get("is_day"), wd.get("rain_prob"))
    if wtype == "mic_audio":
        aud = snap.get("audio") or {}
        mode = widget_cfg.get("mic_mode", "mic")
        return (*common, mode, aud.get("ok"), aud.get("mic_muted"), aud.get("mic_vol"), aud.get("muted"), aud.get("vol"))
    if wtype == "docker":
        dk = snap.get("docker") or {}
        return (*common, dk.get("available"), dk.get("running"), dk.get("total"), dk.get("stopped"), dk.get("unhealthy"))
    if wtype == "network":
        net = snap.get("network") or {}
        mode = widget_cfg.get("net_mode", "speed")
        if mode == "vpn":
            return (*common, "vpn", bool(net.get("vpn_active")), net.get("vpn_iface", ""))
        return (*common, "speed", format_rate(net.get("rx_bps", 0)), format_rate(net.get("tx_bps", 0)))
    if wtype == "custom_cmd":
        cd = (snap.get("custom") or {}).get(str(slot_key)) or {}
        return (*common, widget_cfg.get("cmd", ""), cd.get("ok"), cd.get("exit_code"), cd.get("line1", ""), cd.get("line2", ""))
    if wtype == "scene":
        return (*common, str(scene_name or ""), int(page_num))
    if wtype == "image":
        ip = widget_cfg.get("image", "")
        mt = Path(ip).stat().st_mtime if ip and Path(ip).is_file() else 0
        return (*common, ip, mt)
    return ("none",)


# ---- Crisp Pillow Vector Glyphs ----

def _draw_cloud(draw: ImageDraw.ImageDraw, cx: float, cy: float, S: int, fill):
    draw.ellipse((cx - 12 * S, cy - 3 * S, cx + 1 * S, cy + 9 * S), fill=fill)
    draw.ellipse((cx - 5 * S, cy - 10 * S, cx + 10 * S, cy + 5 * S), fill=fill)
    draw.ellipse((cx + 3 * S, cy - 2 * S, cx + 14 * S, cy + 9 * S), fill=fill)
    draw.rectangle((cx - 7 * S, cy + 2 * S, cx + 10 * S, cy + 9 * S), fill=fill)


def _draw_weather_glyph(draw: ImageDraw.ImageDraw, cx: float, cy: float, S: int, code: int, is_day: int, accent, fg):
    sun_col = "#ffd166" if not (fg == "#ffffff") else "#ffffff"
    cloud_col = "#d8e0ec" if not (fg == "#ffffff") else "#ffffff"
    rain_col = "#6ec1ff" if not (fg == "#ffffff") else "#ffffff"
    bolt_col = "#ffe066" if not (fg == "#ffffff") else "#ffffff"

    if code in (0, 1):
        if is_day:
            r = 7 * S
            for ang in range(0, 360, 45):
                rad = math.radians(ang)
                x0 = cx + math.cos(rad) * (r + 2 * S)
                y0 = cy + math.sin(rad) * (r + 2 * S)
                x1 = cx + math.cos(rad) * (r + 5.5 * S)
                y1 = cy + math.sin(rad) * (r + 5.5 * S)
                draw.line((x0, y0, x1, y1), fill=sun_col, width=max(2, round(1.8 * S)))
            draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=sun_col)
        else:
            r = 9 * S
            draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=sun_col)
            cut = (192, 28, 40) if fg == "#ffffff" else (24, 28, 38)
            draw.ellipse((cx - r + 6 * S, cy - r - 2 * S, cx + r + 5 * S, cy + r - 3 * S), fill=cut)
    elif code == 2:
        if is_day:
            draw.ellipse((cx - 11 * S, cy - 11 * S, cx + 1 * S, cy + 1 * S), fill=sun_col)
        _draw_cloud(draw, cx + 2 * S, cy + 2 * S, S, cloud_col)
    elif code == 3:
        _draw_cloud(draw, cx, cy, S, cloud_col)
    elif code in (45, 48):
        for off in (-6, 0, 6):
            draw.rounded_rectangle((cx - 13 * S, cy + off * S - 1.5 * S, cx + 13 * S, cy + off * S + 1.5 * S), radius=2 * S, fill=cloud_col)
    elif code in (51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82):
        _draw_cloud(draw, cx, cy - 3 * S, S, cloud_col)
        for dx in (-7, 0, 7):
            draw.line((cx + dx * S, cy + 8 * S, cx + (dx - 2) * S, cy + 14 * S), fill=rain_col, width=max(2, round(2 * S)))
    elif code in (71, 73, 75, 77, 85, 86):
        _draw_cloud(draw, cx, cy - 3 * S, S, cloud_col)
        for dx in (-7, 0, 7):
            draw.ellipse((cx + dx * S - 2 * S, cy + 9 * S, cx + dx * S + 2 * S, cy + 13 * S), fill=cloud_col)
    elif code in (95, 96, 99):
        _draw_cloud(draw, cx, cy - 4 * S, S, cloud_col)
        pts = [(cx + 2 * S, cy + 4 * S), (cx - 4 * S, cy + 11 * S), (cx + 1 * S, cy + 11 * S), (cx - 3 * S, cy + 18 * S), (cx + 6 * S, cy + 9 * S), (cx + 1 * S, cy + 9 * S)]
        draw.polygon(pts, fill=bolt_col)
    else:
        _draw_cloud(draw, cx, cy, S, accent)


def _draw_battery_glyph(draw: ImageDraw.ImageDraw, cx: float, cy: float, S: int, pct: int, color, fg):
    bw, bh = 28 * S, 14 * S
    x0, y0 = cx - bw / 2 - 1 * S, cy - bh / 2
    x1, y1 = x0 + bw, y0 + bh
    draw.rounded_rectangle((x0, y0, x1, y1), radius=3 * S, outline=fg, width=max(2, round(1.8 * S)))
    draw.rounded_rectangle((x1 + 1 * S, cy - 3.5 * S, x1 + 4 * S, cy + 3.5 * S), radius=1 * S, fill=fg)
    pad = 3 * S
    inner_w = max(0, (x1 - x0) - 2 * pad)
    fw = max(2 * S if pct > 0 else 0, inner_w * max(0, min(100, pct)) / 100.0)
    if fw > 0:
        draw.rounded_rectangle((x0 + pad, y0 + pad, x0 + pad + fw, y1 - pad), radius=1.5 * S, fill=color)


def _draw_mic_glyph(draw: ImageDraw.ImageDraw, cx: float, cy: float, S: int, muted: bool, color, fg):
    c = color
    # Capsule
    draw.rounded_rectangle((cx - 5 * S, cy - 13 * S, cx + 5 * S, cy + 2 * S), radius=5 * S, fill=c)
    # Cradle arc
    draw.arc((cx - 9 * S, cy - 7 * S, cx + 9 * S, cy + 7 * S), start=0, end=180, fill=c, width=max(2, round(2 * S)))
    # Stem + base
    draw.line((cx, cy + 7 * S, cx, cy + 12 * S), fill=c, width=max(2, round(2 * S)))
    draw.line((cx - 6 * S, cy + 12 * S, cx + 6 * S, cy + 12 * S), fill=c, width=max(2, round(2 * S)))
    if muted:
        slash = "#ffffff" if fg == "#ffffff" else COLOR_ALERT
        draw.line((cx - 12 * S, cy - 11 * S, cx + 12 * S, cy + 13 * S), fill=slash, width=max(3, round(3 * S)))


def _draw_speaker_glyph(draw: ImageDraw.ImageDraw, cx: float, cy: float, S: int, muted: bool, color, fg):
    draw.polygon([
        (cx - 11 * S, cy - 4 * S),
        (cx - 5 * S, cy - 4 * S),
        (cx + 2 * S, cy - 10 * S),
        (cx + 2 * S, cy + 10 * S),
        (cx - 5 * S, cy + 4 * S),
        (cx - 11 * S, cy + 4 * S),
    ], fill=color)
    if muted:
        slash = "#ffffff" if fg == "#ffffff" else COLOR_ALERT
        draw.line((cx + 5 * S, cy - 5 * S, cx + 13 * S, cy + 5 * S), fill=slash, width=max(2, round(2.5 * S)))
        draw.line((cx + 13 * S, cy - 5 * S, cx + 5 * S, cy + 5 * S), fill=slash, width=max(2, round(2.5 * S)))
    else:
        draw.arc((cx - 1 * S, cy - 6 * S, cx + 8 * S, cy + 6 * S), start=-55, end=55, fill=color, width=max(2, round(2 * S)))
        draw.arc((cx - 1 * S, cy - 10 * S, cx + 13 * S, cy + 10 * S), start=-55, end=55, fill=color, width=max(2, round(2 * S)))


def _draw_centered_text(draw: ImageDraw.ImageDraw, text: str, y: float, W: int, fnt, fill):
    bb = draw.textbbox((0, 0), text, font=fnt)
    tw = bb[2] - bb[0]
    draw.text(((W - tw) / 2, y), text, font=fnt, fill=fill)


def render_side_widget(
    slot,
    widget_cfg: dict,
    snapshot: dict | None = None,
    scene_name: str = "",
    page_num: int = 1,
    size: int = 80,
    blink_phase: bool = False,
    alert_eval: dict | None = None,
    out_path: Path | None = None,
    *,
    config_dir: Path,
    font_fn,
    fit_cover_fn,
    ss: int = 3,
    metrics: dict | None = None,
) -> Path:
    """Render one vertical side-bar widget tile (default 80x80 JPEG)."""
    config_dir.mkdir(parents=True, exist_ok=True)
    out = Path(out_path) if out_path is not None else (config_dir / f"side-{slot}.jpg")
    out.parent.mkdir(parents=True, exist_ok=True)

    wtype = widget_cfg.get("type", "none")
    if wtype == "none":
        Image.new("RGB", (size, size), (0, 0, 0)).save(out, quality=92)
        return out

    snap = _snapshot_from_legacy(snapshot, metrics)
    m = snap.get("metrics") or {}
    S = max(1, int(ss))
    W = H = size * S
    custom_label = str(widget_cfg.get("label") or "").strip().upper()

    # Determine effective accent & inverted blink alert mode
    if alert_eval is None:
        alert_eval = evaluate_widget_alert(widget_cfg, snap, slot_key=str(slot))
    is_alert = bool(alert_eval.get("is_alert"))
    blink_invert = is_alert and bool(blink_phase) and widget_cfg.get("alert_mode") in ("blink", "both")
    traffic_col = alert_eval.get("traffic_color")
    accent_hex = traffic_col or widget_cfg.get("color", "#54a9e8")
    accent = _hex_rgb(accent_hex)

    if wtype == "image":
        img_path = Path(str(widget_cfg.get("image") or "").strip())
        if img_path.is_file():
            try:
                raw = Image.open(img_path).convert("RGBA")
                full = fit_cover_fn(raw, W, H)
                if custom_label:
                    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
                    od = ImageDraw.Draw(ov)
                    od.rectangle((0, H - 19 * S, W, H), fill=(8, 10, 14, 185))
                    full = Image.alpha_composite(full, ov)
                    dd = ImageDraw.Draw(full)
                    _draw_centered_text(dd, custom_label[:12], H - 15 * S, W, font_fn(8 * S, True), "#f2f4f8")
                mask = Image.new("L", (W, H), 0)
                ImageDraw.Draw(mask).rounded_rectangle((0, 0, W - 1, H - 1), radius=12 * S, fill=255)
                full.putalpha(mask)
                canvas = Image.alpha_composite(Image.new("RGBA", (W, H), (0, 0, 0, 255)), full)
                canvas.convert("RGB").resize((size, size), Image.Resampling.BOX).save(out, quality=92)
                return out
            except Exception:
                pass
        Image.new("RGB", (size, size), (0, 0, 0)).save(out, quality=92)
        return out

    # Background card
    image = Image.new("RGB", (W, H), COLOR_BLINK_BG if blink_invert else "#0b0d11")
    draw = ImageDraw.Draw(image)
    if blink_invert:
        draw.rounded_rectangle((2 * S, 2 * S, W - 3 * S, H - 3 * S), radius=12 * S, fill=COLOR_BLINK_BG, outline=COLOR_BLINK_BORDER, width=max(2, round(1.5 * S)))
        fg_main = "#ffffff"
        fg_kicker = "#ffe5e0"
        fg_sub = "#ffd0c7"
        glyph_col = "#ffffff"
    else:
        top_rgb = (round(14 + accent[0] * 0.14), round(17 + accent[1] * 0.14), round(22 + accent[2] * 0.14))
        bot_rgb = (10, 12, 16)
        for y in range(H):
            t = y / max(1, H - 1)
            c = tuple(round(top_rgb[idx] * (1 - t) + bot_rgb[idx] * t) for idx in range(3))
            draw.line((0, y, W, y), fill=c)
        border = (round(accent[0] * 0.65), round(accent[1] * 0.65), round(accent[2] * 0.65))
        draw.rounded_rectangle((2 * S, 2 * S, W - 3 * S, H - 3 * S), radius=12 * S, outline=border, width=S)
        fg_main = "#f4f6fa"
        fg_kicker = accent
        fg_sub = "#9ba3b0"
        glyph_col = accent

    # Custom vector-glyph layouts for rich widgets
    if wtype == "weather":
        city_key = str(widget_cfg.get("city") or "").strip().lower()
        wd = (snap.get("weather") or {}).get(city_key) or {}
        if wd.get("ok") and wd.get("temp") is not None:
            _draw_weather_glyph(draw, W / 2, 23 * S, S, int(wd.get("code", 0)), int(wd.get("is_day", 1)), glyph_col, fg_main)
            temp_txt = f"{wd['temp']}°"
            _draw_centered_text(draw, temp_txt, 38 * S, W, font_fn(20 * S, True), fg_main)
            if custom_label:
                sub = custom_label[:10]
            elif wd.get("rain_prob") is not None and int(wd["rain_prob"]) >= 20:
                sub = f"LLUV {wd['rain_prob']}%"
            else:
                sub = str(wd.get("city_resolved") or city_key).upper()[:10]
            _draw_centered_text(draw, sub, 62 * S, W, font_fn(8 * S, True), fg_sub)
        else:
            _draw_centered_text(draw, custom_label or "TIEMPO", 12 * S, W, font_fn(9 * S, True), fg_kicker)
            _draw_centered_text(draw, "…" if city_key else "CIUDAD", 33 * S, W, font_fn(14 * S, True), fg_main)
            if city_key:
                _draw_centered_text(draw, city_key.upper()[:10], 59 * S, W, font_fn(8 * S, True), fg_sub)
    elif wtype == "peripheral_battery":
        dev = select_peripheral(widget_cfg, snap.get("peripherals"))
        if dev is not None:
            kicker = custom_label or dev.get("short_name", "DEV")[:10]
            pct = int(dev.get("percentage", 0))
            _draw_centered_text(draw, kicker, 9 * S, W, font_fn(8 * S, True), fg_kicker)
            bat_col = "#ffffff" if blink_invert else (traffic_col or (COLOR_ALERT if dev.get("low") else (COLOR_WARN if pct <= 40 else accent_hex)))
            _draw_battery_glyph(draw, W / 2, 31 * S, S, pct, bat_col, fg_main)
            val_txt = dev["level_label"] if (dev.get("level") in (3, 4) and pct == 0) else f"{pct}%"
            if dev.get("charging"):
                val_txt = f"{pct}%+"
            _draw_centered_text(draw, val_txt, 46 * S, W, font_fn(17 * S, True), fg_main)
        else:
            _draw_centered_text(draw, custom_label or "BAT", 11 * S, W, font_fn(9 * S, True), fg_kicker)
            _draw_centered_text(draw, "N/A", 33 * S, W, font_fn(18 * S, True), fg_main)
            _draw_centered_text(draw, "SIN DISP", 60 * S, W, font_fn(8 * S, True), fg_sub)
    elif wtype == "mic_audio":
        aud = snap.get("audio") or {}
        is_vol = widget_cfg.get("mic_mode") == "vol"
        muted = bool(aud.get("muted")) if is_vol else bool(aud.get("mic_muted"))
        vol = int(aud.get("vol", 0)) if is_vol else int(aud.get("mic_vol", 0))
        icon_col = "#ffffff" if blink_invert else (COLOR_ALERT if muted else (traffic_col or accent_hex))
        if is_vol:
            _draw_speaker_glyph(draw, W / 2, 30 * S, S, muted, icon_col, fg_main)
            _draw_centered_text(draw, custom_label or "VOL", 8 * S, W, font_fn(8 * S, True), fg_kicker)
            _draw_centered_text(draw, "MUTE" if muted else f"{vol}%", 50 * S, W, font_fn(15 * S, True), fg_main)
        else:
            _draw_mic_glyph(draw, W / 2, 30 * S, S, muted, icon_col, fg_main)
            _draw_centered_text(draw, custom_label or "MIC", 8 * S, W, font_fn(8 * S, True), fg_kicker)
            _draw_centered_text(draw, "OFF" if muted else "ON", 50 * S, W, font_fn(15 * S, True), fg_main)
    elif wtype == "network":
        net = snap.get("network") or {}
        if widget_cfg.get("net_mode") == "vpn":
            up = bool(net.get("vpn_active"))
            _draw_centered_text(draw, custom_label or "VPN", 11 * S, W, font_fn(9 * S, True), fg_kicker)
            _draw_centered_text(draw, "ON" if up else "OFF", 30 * S, W, font_fn(20 * S, True), fg_main)
            sub = str(net.get("vpn_iface") or ("ACTIVA" if up else "CAÍDA")).upper()[:10]
            _draw_centered_text(draw, sub, 59 * S, W, font_fn(8 * S, True), fg_sub)
        else:
            _draw_centered_text(draw, custom_label or "RED", 10 * S, W, font_fn(9 * S, True), fg_kicker)
            rx_s = f"↓{format_rate(net.get('rx_bps', 0))}"
            tx_s = f"↑{format_rate(net.get('tx_bps', 0))}"
            _draw_centered_text(draw, rx_s, 29 * S, W, font_fn(15 * S, True), fg_main)
            _draw_centered_text(draw, tx_s, 51 * S, W, font_fn(13 * S, True), fg_sub)
    else:
        # Standard metric/card layout
        now = time.localtime()
        kicker = custom_label
        big = "—"
        sub = ""
        pct = None

        if wtype == "clock":
            kicker = kicker or "HORA"
            big = time.strftime("%H:%M", now)
            sub = time.strftime("%d/%m", now)
        elif wtype == "date":
            days = ("LUN", "MAR", "MIÉ", "JUE", "VIE", "SÁB", "DOM")
            months = ("ENE", "FEB", "MAR", "ABR", "MAY", "JUN", "JUL", "AGO", "SEP", "OCT", "NOV", "DIC")
            kicker = kicker or days[now.tm_wday]
            big = f"{now.tm_mday:02d}"
            sub = months[now.tm_mon - 1]
        elif wtype == "cpu":
            pct = int(m.get("cpu", 0))
            kicker = kicker or "CPU"
            big = f"{pct}%"
        elif wtype == "ram":
            pct = int(m.get("ram", 0))
            kicker = kicker or "RAM"
            big = f"{pct}%"
        elif wtype == "temp":
            tv = m.get("temp")
            kicker = kicker or "TEMP"
            big = f"{tv}°" if tv is not None else "N/A"
            pct = max(0, min(100, int(round((tv - 25) * 100 / 70)))) if tv is not None else None
        elif wtype == "disk":
            pct = int(m.get("disk", 0))
            kicker = kicker or "DISK"
            big = f"{pct}%"
        elif wtype == "battery":
            bv = m.get("battery")
            kicker = kicker or ("BAT +" if m.get("charging") else "BAT")
            big = f"{bv}%" if bv is not None else "AC"
            pct = bv
        elif wtype == "docker":
            dk = snap.get("docker") or {}
            kicker = kicker or "DOCKER"
            if dk.get("available"):
                big = f"{dk.get('running', 0)} UP"
                if dk.get("unhealthy", 0) > 0:
                    sub = f"{dk['unhealthy']} FAIL"
                elif dk.get("stopped", 0) > 0:
                    sub = f"{dk['stopped']} STOP"
                else:
                    sub = f"{dk.get('total', 0)} OK"
            else:
                big = "N/A"
                sub = "OFF"
        elif wtype == "custom_cmd":
            cd = (snap.get("custom") or {}).get(str(slot)) or {}
            kicker = kicker or "CMD"
            big = str(cd.get("line1") or "…")[:8]
            sub = str(cd.get("line2") or "")[:10]
        elif wtype == "scene":
            kicker = kicker or f"P{page_num}"
            big = (str(scene_name or "—").strip()[:8] or "—")

        _draw_centered_text(draw, kicker[:10], 11 * S, W, font_fn(9 * S, True), fg_kicker)
        big_size = 20 if len(big) <= 4 else (17 if len(big) == 5 else 13)
        bf = font_fn(big_size * S, True)
        bb = draw.textbbox((0, 0), big, font=bf)
        by = 28 * S if (pct is not None or sub) else (H - (bb[3] - bb[1])) / 2 + 4 * S
        draw.text(((W - (bb[2] - bb[0])) / 2, by), big, font=bf, fill=fg_main)

        if pct is not None:
            bx0, bx1, by0, by1 = 12 * S, W - 12 * S, H - 18 * S, H - 11 * S
            track_col = "#8c141d" if blink_invert else "#222730"
            bar_col = "#ffffff" if blink_invert else accent
            draw.rounded_rectangle((bx0, by0, bx1, by1), radius=3 * S, fill=track_col)
            fw = max(4 * S, int((bx1 - bx0) * (max(0, min(100, pct)) / 100.0)))
            draw.rounded_rectangle((bx0, by0, bx0 + fw, by1), radius=3 * S, fill=bar_col)
        elif sub:
            _draw_centered_text(draw, sub[:10], H - 20 * S, W, font_fn(9 * S, True), fg_sub)

    art = image.convert("RGBA")
    mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, W - 1, H - 1), radius=12 * S, fill=255)
    art.putalpha(mask)
    canvas = Image.alpha_composite(Image.new("RGBA", (W, H), (0, 0, 0, 255)), art)
    canvas.convert("RGB").resize((size, size), Image.Resampling.BOX).save(out, quality=92)
    return out
