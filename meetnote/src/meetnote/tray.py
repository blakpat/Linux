"""Pure Gio.DBus StatusNotifierItem + DBusMenu system tray icon for GTK4.

Avoids importing GTK3 / AppIndicator3 inside a GTK4 process and works natively
with GNOME `ubuntu-appindicators`, Dash to Panel, KDE, XFCE, X11, and Wayland.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Callable

from gi.repository import Gio, GLib

log = logging.getLogger(__name__)

_SNI_XML = """
<node>
  <interface name="org.kde.StatusNotifierItem">
    <property name="Category" type="s" access="read"/>
    <property name="Id" type="s" access="read"/>
    <property name="Title" type="s" access="read"/>
    <property name="Status" type="s" access="read"/>
    <property name="IconName" type="s" access="read"/>
    <property name="IconThemePath" type="s" access="read"/>
    <property name="ToolTip" type="(sa(iiay)ss)" access="read"/>
    <property name="ItemIsMenu" type="b" access="read"/>
    <property name="Menu" type="o" access="read"/>
    <method name="ContextMenu">
      <arg type="i" name="x" direction="in"/>
      <arg type="i" name="y" direction="in"/>
    </method>
    <method name="Activate">
      <arg type="i" name="x" direction="in"/>
      <arg type="i" name="y" direction="in"/>
    </method>
    <method name="SecondaryActivate">
      <arg type="i" name="x" direction="in"/>
      <arg type="i" name="y" direction="in"/>
    </method>
    <method name="Scroll">
      <arg type="i" name="delta" direction="in"/>
      <arg type="s" name="orientation" direction="in"/>
    </method>
    <signal name="NewTitle"/>
    <signal name="NewIcon"/>
    <signal name="NewStatus">
      <arg type="s" name="status"/>
    </signal>
    <signal name="NewToolTip"/>
  </interface>
</node>
"""

_MENU_XML = """
<node>
  <interface name="com.canonical.dbusmenu">
    <property name="Version" type="u" access="read"/>
    <property name="TextDirection" type="s" access="read"/>
    <property name="Status" type="s" access="read"/>
    <property name="IconThemePath" type="as" access="read"/>
    <method name="GetLayout">
      <arg type="i" name="parentId" direction="in"/>
      <arg type="i" name="recursionDepth" direction="in"/>
      <arg type="as" name="propertyNames" direction="in"/>
      <arg type="u" name="revision" direction="out"/>
      <arg type="(ia{sv}av)" name="layout" direction="out"/>
    </method>
    <method name="GetGroupProperties">
      <arg type="ai" name="ids" direction="in"/>
      <arg type="as" name="propertyNames" direction="in"/>
      <arg type="a(ia{sv})" name="properties" direction="out"/>
    </method>
    <method name="GetProperty">
      <arg type="i" name="id" direction="in"/>
      <arg type="s" name="name" direction="in"/>
      <arg type="v" name="value" direction="out"/>
    </method>
    <method name="Event">
      <arg type="i" name="id" direction="in"/>
      <arg type="s" name="eventId" direction="in"/>
      <arg type="v" name="data" direction="in"/>
      <arg type="u" name="timestamp" direction="in"/>
    </method>
    <method name="EventGroup">
      <arg type="a(isvu)" name="events" direction="in"/>
      <arg type="ai" name="idErrors" direction="out"/>
    </method>
    <method name="AboutToShow">
      <arg type="i" name="id" direction="in"/>
      <arg type="b" name="needUpdate" direction="out"/>
    </method>
    <method name="AboutToShowGroup">
      <arg type="ai" name="ids" direction="in"/>
      <arg type="ai" name="updatesNeeded" direction="out"/>
      <arg type="ai" name="idErrors" direction="out"/>
    </method>
    <signal name="ItemsPropertiesUpdated">
      <arg type="a(ia{sv})" name="updatedProps"/>
      <arg type="a(ias)" name="removedProps"/>
    </signal>
    <signal name="LayoutUpdated">
      <arg type="u" name="revision"/>
      <arg type="i" name="parent"/>
    </signal>
  </interface>
</node>
"""

_ITEM_SHOW = 1
_ITEM_TOGGLE_REC = 2
_ITEM_PAUSE = 3
_ITEM_SEP = 4
_ITEM_QUIT = 5


def build_menu_entries(*, recording: bool, paused: bool) -> list[tuple[int, dict[str, GLib.Variant]]]:
    """Return ordered `(id, properties_dict)` entries for DBusMenu."""
    rec_label = "Detener y transcribir" if recording else "Iniciar grabación"
    entries: list[tuple[int, dict[str, GLib.Variant]]] = [
        (
            _ITEM_SHOW,
            {
                "label": GLib.Variant("s", "Mostrar MeetNote"),
                "enabled": GLib.Variant("b", True),
                "visible": GLib.Variant("b", True),
            },
        ),
        (
            _ITEM_TOGGLE_REC,
            {
                "label": GLib.Variant("s", rec_label),
                "enabled": GLib.Variant("b", True),
                "visible": GLib.Variant("b", True),
            },
        ),
    ]
    if recording:
        entries.append(
            (
                _ITEM_PAUSE,
                {
                    "label": GLib.Variant("s", "Reanudar grabación" if paused else "Pausar grabación"),
                    "enabled": GLib.Variant("b", True),
                    "visible": GLib.Variant("b", True),
                },
            )
        )
    entries.append(
        (
            _ITEM_SEP,
            {
                "type": GLib.Variant("s", "separator"),
                "visible": GLib.Variant("b", True),
            },
        )
    )
    entries.append(
        (
            _ITEM_QUIT,
            {
                "label": GLib.Variant("s", "Salir"),
                "enabled": GLib.Variant("b", True),
                "visible": GLib.Variant("b", True),
            },
        )
    )
    return entries


class TrayIcon:
    """Registers a StatusNotifierItem tray indicator on the session D-Bus."""

    def __init__(
        self,
        *,
        on_show: Callable[[], None],
        on_toggle_record: Callable[[], None],
        on_pause_toggle: Callable[[], None],
        on_quit: Callable[[], None],
        icon_theme_path: str = "",
    ) -> None:
        self._on_show = on_show
        self._on_toggle_record = on_toggle_record
        self._on_pause_toggle = on_pause_toggle
        self._on_quit = on_quit
        self._icon_theme_path = icon_theme_path

        self._bus: Gio.DBusConnection | None = None
        self._bus_name = f"org.kde.StatusNotifierItem-{os.getpid()}-1"
        self._owner_id = 0
        self._sni_reg_id = 0
        self._menu_reg_id = 0
        self._revision = 1

        self._recording = False
        self._paused = False
        self._tooltip_text = "MeetNote"
        self._icon_name = "io.github.meetnote.App"

    def start(self) -> bool:
        try:
            self._bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            sni_info = Gio.DBusNodeInfo.new_for_xml(_SNI_XML)
            menu_info = Gio.DBusNodeInfo.new_for_xml(_MENU_XML)

            self._sni_reg_id = self._bus.register_object(
                "/StatusNotifierItem",
                sni_info.interfaces[0],
                self._on_sni_call,
                self._on_sni_get_prop,
                None,
            )
            self._menu_reg_id = self._bus.register_object(
                "/MenuBar",
                menu_info.interfaces[0],
                self._on_menu_call,
                self._on_menu_get_prop,
                None,
            )
            self._owner_id = Gio.bus_own_name_on_connection(
                self._bus,
                self._bus_name,
                Gio.BusNameOwnerFlags.NONE,
                None,
                None,
            )
            self._register_with_watcher()
            return True
        except Exception as exc:
            log.debug("Tray icon registration skipped: %s", exc)
            return False

    def _register_with_watcher(self) -> None:
        if not self._bus:
            return
        try:
            self._bus.call(
                "org.kde.StatusNotifierWatcher",
                "/StatusNotifierWatcher",
                "org.kde.StatusNotifierWatcher",
                "RegisterStatusNotifierItem",
                GLib.Variant("(s)", (self._bus_name,)),
                None,
                Gio.DBusCallFlags.NONE,
                -1,
                None,
                None,
                None,
            )
        except Exception as exc:
            log.debug("RegisterStatusNotifierItem failed: %s", exc)

    def update_state(
        self,
        *,
        recording: bool,
        paused: bool = False,
        tooltip: str | None = None,
    ) -> None:
        changed_state = (recording != self._recording) or (paused != self._paused)
        self._recording = recording
        self._paused = paused
        new_icon = "io.github.meetnote.App-recording" if recording else "io.github.meetnote.App"
        icon_changed = new_icon != self._icon_name
        self._icon_name = new_icon
        if tooltip is not None:
            self._tooltip_text = tooltip
        elif recording:
            self._tooltip_text = "MeetNote — En pausa" if paused else "MeetNote — Grabando reunión"
        else:
            self._tooltip_text = "MeetNote"

        if not self._bus:
            return
        try:
            if icon_changed:
                self._bus.emit_signal(
                    None,
                    "/StatusNotifierItem",
                    "org.kde.StatusNotifierItem",
                    "NewIcon",
                    None,
                )
            self._bus.emit_signal(
                None,
                "/StatusNotifierItem",
                "org.kde.StatusNotifierItem",
                "NewToolTip",
                None,
            )
            if changed_state:
                self._revision += 1
                self._bus.emit_signal(
                    None,
                    "/MenuBar",
                    "com.canonical.dbusmenu",
                    "LayoutUpdated",
                    GLib.Variant("(ui)", (self._revision, 0)),
                )
        except Exception as exc:
            log.debug("Tray state emit failed: %s", exc)

    def stop(self) -> None:
        if self._bus:
            if self._sni_reg_id:
                self._bus.unregister_object(self._sni_reg_id)
                self._sni_reg_id = 0
            if self._menu_reg_id:
                self._bus.unregister_object(self._menu_reg_id)
                self._menu_reg_id = 0
        if self._owner_id:
            Gio.bus_unown_name(self._owner_id)
            self._owner_id = 0
        self._bus = None

    # ── StatusNotifierItem handlers ──────────────────────────────────────────

    def _on_sni_get_prop(self, _conn, _sender, _path, _iface, prop_name: str):
        if prop_name == "Category":
            return GLib.Variant("s", "ApplicationStatus")
        if prop_name == "Id":
            return GLib.Variant("s", "io.github.meetnote.App")
        if prop_name == "Title":
            return GLib.Variant("s", "MeetNote")
        if prop_name == "Status":
            return GLib.Variant("s", "Active")
        if prop_name == "IconName":
            return GLib.Variant("s", self._icon_name)
        if prop_name == "IconThemePath":
            return GLib.Variant("s", self._icon_theme_path)
        if prop_name == "ToolTip":
            return GLib.Variant(
                "(sa(iiay)ss)",
                (self._icon_name, [], "MeetNote", self._tooltip_text),
            )
        if prop_name == "ItemIsMenu":
            return GLib.Variant("b", False)
        if prop_name == "Menu":
            return GLib.Variant("o", "/MenuBar")
        return None

    def _on_sni_call(self, _conn, _sender, _path, _iface, method_name: str, _params, invocation):
        if method_name == "Activate":
            GLib.idle_add(lambda: (self._on_show(), False)[1])
        elif method_name == "SecondaryActivate":
            GLib.idle_add(lambda: (self._on_toggle_record(), False)[1])
        invocation.return_value(None)

    # ── DBusMenu handlers ────────────────────────────────────────────────────

    def _on_menu_get_prop(self, _conn, _sender, _path, _iface, prop_name: str):
        if prop_name == "Version":
            return GLib.Variant("u", 3)
        if prop_name == "TextDirection":
            return GLib.Variant("s", "ltr")
        if prop_name == "Status":
            return GLib.Variant("s", "normal")
        if prop_name == "IconThemePath":
            return GLib.Variant("as", [self._icon_theme_path] if self._icon_theme_path else [])
        return None

    def _layout_variant(self) -> GLib.Variant:
        entries = build_menu_entries(recording=self._recording, paused=self._paused)
        children = [
            GLib.Variant("(ia{sv}av)", (item_id, props, []))
            for item_id, props in entries
        ]
        root_props = {"children-display": GLib.Variant("s", "submenu")}
        return GLib.Variant("(u(ia{sv}av))", (self._revision, (0, root_props, children)))

    def _dispatch_menu_id(self, item_id: int) -> None:
        if item_id == _ITEM_SHOW:
            GLib.idle_add(lambda: (self._on_show(), False)[1])
        elif item_id == _ITEM_TOGGLE_REC:
            GLib.idle_add(lambda: (self._on_toggle_record(), False)[1])
        elif item_id == _ITEM_PAUSE:
            GLib.idle_add(lambda: (self._on_pause_toggle(), False)[1])
        elif item_id == _ITEM_QUIT:
            GLib.idle_add(lambda: (self._on_quit(), False)[1])

    def _on_menu_call(self, _conn, _sender, _path, _iface, method_name: str, params, invocation):
        if method_name == "GetLayout":
            invocation.return_value(self._layout_variant())
            return
        if method_name == "GetGroupProperties":
            ids = list(params.unpack()[0])
            entries = dict(build_menu_entries(recording=self._recording, paused=self._paused))
            out = [(i, entries[i]) for i in ids if i in entries]
            invocation.return_value(GLib.Variant("(a(ia{sv}))", (out,)))
            return
        if method_name == "GetProperty":
            item_id, prop_name = params.unpack()
            entries = dict(build_menu_entries(recording=self._recording, paused=self._paused))
            val = entries.get(item_id, {}).get(prop_name, GLib.Variant("s", ""))
            invocation.return_value(GLib.Variant("(v)", (val,)))
            return
        if method_name == "Event":
            item_id, event_id, _data, _ts = params.unpack()
            if event_id == "clicked":
                self._dispatch_menu_id(int(item_id))
            invocation.return_value(None)
            return
        if method_name == "EventGroup":
            events = params.unpack()[0]
            for item_id, event_id, _data, _ts in events:
                if event_id == "clicked":
                    self._dispatch_menu_id(int(item_id))
            invocation.return_value(GLib.Variant("(ai)", ([],)))
            return
        if method_name == "AboutToShow":
            invocation.return_value(GLib.Variant("(b)", (False,)))
            return
        if method_name == "AboutToShowGroup":
            invocation.return_value(GLib.Variant("(aiai)", ([], [])))
            return
        invocation.return_value(None)

