"""Locale-safe PipeWire / PulseAudio device discovery via pactl."""

from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass


@dataclass(frozen=True)
class AudioDevice:
    name: str
    description: str
    is_monitor: bool
    is_default: bool = False
    state: str = ""

    @property
    def display_label(self) -> str:
        prefix = "★ " if self.is_default else ""
        return f"{prefix}{self.description}"


def _run_pactl(*args: str) -> str:
    env = os.environ.copy()
    env["LC_ALL"] = "C"
    env["LANG"] = "C"
    result = subprocess.run(
        ["pactl", *args],
        capture_output=True,
        text=True,
        env=env,
        timeout=5,
        check=False,
    )
    if result.returncode != 0:
        return ""
    return result.stdout


def parse_pactl_sources(
    sources_text: str,
    default_source: str = "",
    default_sink: str = "",
) -> tuple[list[AudioDevice], list[AudioDevice]]:
    """Parse `LC_ALL=C pactl list sources` output into (microphones, monitors)."""
    default_monitor = f"{default_sink}.monitor" if default_sink else ""
    mics: list[AudioDevice] = []
    monitors: list[AudioDevice] = []

    current: dict[str, str] = {}

    def _flush() -> None:
        name = current.get("name", "").strip()
        if not name:
            return
        desc = current.get("description", name).strip()
        state = current.get("state", "").strip()
        monitor_of = current.get("monitor_of", "").strip()
        is_monitor = name.endswith(".monitor") or (
            bool(monitor_of) and monitor_of.lower() != "n/a"
        )
        if is_monitor:
            if desc.startswith("Monitor of "):
                desc = desc[len("Monitor of ") :]
            monitors.append(
                AudioDevice(
                    name=name,
                    description=desc,
                    is_monitor=True,
                    is_default=(name == default_monitor),
                    state=state,
                )
            )
        else:
            mics.append(
                AudioDevice(
                    name=name,
                    description=desc,
                    is_monitor=False,
                    is_default=(name == default_source),
                    state=state,
                )
            )

    for raw_line in sources_text.splitlines():
        line = raw_line.strip()
        if line.startswith("Source #"):
            _flush()
            current = {}
        elif line.startswith("Name:"):
            current["name"] = line.split(":", 1)[1].strip()
        elif line.startswith("Description:"):
            current["description"] = line.split(":", 1)[1].strip()
        elif line.startswith("State:"):
            current["state"] = line.split(":", 1)[1].strip()
        elif line.startswith("Monitor of Sink:"):
            current["monitor_of"] = line.split(":", 1)[1].strip()
    _flush()

    mics.sort(key=lambda d: (not d.is_default, d.state != "RUNNING", d.description.lower()))
    monitors.sort(key=lambda d: (not d.is_default, d.state != "RUNNING", d.description.lower()))
    return mics, monitors


def list_audio_devices() -> tuple[list[AudioDevice], list[AudioDevice]]:
    """Return available (microphones, system_monitors) on this Linux host."""
    default_source = _run_pactl("get-default-source").strip()
    default_sink = _run_pactl("get-default-sink").strip()
    raw = _run_pactl("list", "sources")
    if not raw:
        return [], []
    return parse_pactl_sources(raw, default_source=default_source, default_sink=default_sink)


def resolve_device(
    configured: str,
    devices: list[AudioDevice],
) -> str | None:
    """Resolve 'default' or a saved device name to an existing Pulse/PipeWire source."""
    if not devices:
        return None
    if configured and configured != "default":
        for dev in devices:
            if dev.name == configured:
                return dev.name
    for dev in devices:
        if dev.is_default:
            return dev.name
    return devices[0].name

