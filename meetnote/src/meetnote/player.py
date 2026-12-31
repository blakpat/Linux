"""Lightweight GStreamer audio player for reviewing recorded meetings."""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path

import gi

gi.require_version("Gst", "1.0")
from gi.repository import GLib, Gst

log = logging.getLogger(__name__)
Gst.init(None)


class AudioPlayer:
    """Simple playbin wrapper supporting play/pause, seek, and position polling."""

    def __init__(
        self,
        *,
        on_position: Callable[[float, float], None] | None = None,
        on_state_changed: Callable[[bool], None] | None = None,
    ) -> None:
        self._on_position = on_position
        self._on_state_changed = on_state_changed
        self._playbin = Gst.ElementFactory.make("playbin", "meetnote-player")
        self._loaded_path: str = ""
        self._playing = False
        self._duration = 0.0
        self._tick_id: int | None = None
        if self._playbin:
            bus = self._playbin.get_bus()
            bus.add_signal_watch()
            bus.connect("message", self._on_bus_message)

    @property
    def is_playing(self) -> bool:
        return self._playing

    @property
    def loaded_path(self) -> str:
        return self._loaded_path

    def load(self, path: Path | str) -> None:
        p = Path(path)
        if not self._playbin:
            return
        if str(p) == self._loaded_path:
            return
        self.stop()
        self._loaded_path = str(p)
        self._duration = 0.0
        if p.is_file():
            self._playbin.set_property("uri", p.resolve().as_uri())

    def toggle_play(self) -> None:
        if not self._playbin or not self._loaded_path:
            return
        if self._playing:
            self.pause()
        else:
            self.play()

    def play(self) -> None:
        if not self._playbin or not self._loaded_path:
            return
        self._playbin.set_state(Gst.State.PLAYING)
        self._playing = True
        self._start_tick()
        if self._on_state_changed:
            self._on_state_changed(True)

    def pause(self) -> None:
        if not self._playbin:
            return
        self._playbin.set_state(Gst.State.PAUSED)
        self._playing = False
        self._stop_tick()
        if self._on_state_changed:
            self._on_state_changed(False)

    def stop(self) -> None:
        if self._playbin:
            self._playbin.set_state(Gst.State.NULL)
        self._playing = False
        self._stop_tick()
        if self._on_state_changed:
            self._on_state_changed(False)

    def seek(self, seconds: float) -> None:
        if not self._playbin or not self._loaded_path:
            return
        ns = max(0, int(seconds * Gst.SECOND))
        self._playbin.seek_simple(
            Gst.Format.TIME,
            Gst.SeekFlags.FLUSH | Gst.SeekFlags.KEY_UNIT,
            ns,
        )
        if self._on_position:
            self._on_position(max(0.0, seconds), self._duration)

    def _start_tick(self) -> None:
        if self._tick_id is None:
            self._tick_id = GLib.timeout_add(200, self._tick)

    def _stop_tick(self) -> None:
        if self._tick_id is not None:
            GLib.source_remove(self._tick_id)
            self._tick_id = None

    def _tick(self) -> bool:
        if not self._playbin or not self._playing:
            self._tick_id = None
            return False
        ok_pos, pos_ns = self._playbin.query_position(Gst.Format.TIME)
        ok_dur, dur_ns = self._playbin.query_duration(Gst.Format.TIME)
        pos = (pos_ns / float(Gst.SECOND)) if ok_pos and pos_ns >= 0 else 0.0
        if ok_dur and dur_ns > 0:
            self._duration = dur_ns / float(Gst.SECOND)
        if self._on_position:
            self._on_position(pos, self._duration)
        return True

    def _on_bus_message(self, _bus: Gst.Bus, msg: Gst.Message) -> None:
        if msg.type == Gst.MessageType.EOS:
            self.seek(0.0)
            self.pause()
        elif msg.type == Gst.MessageType.ERROR:
            err, debug = msg.parse_error()
            log.debug("Audio player error: %s / %s", err, debug)
            self.stop()

