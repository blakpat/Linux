#!/usr/bin/env python3
"""Zero-dependency system tray icon via D-Bus StatusNotifierItem + DBusMenu.

Runs directly on GLib/Gio inside the GTK4 process — no GTK3 subprocess,
no AyatanaAppIndicator3 dependency. Works natively with Ubuntu GNOME's
built-in ubuntu-appindicators extension, KDE Plasma, XFCE, and Waybar.
"""
from __future__ import annotations

import logging
import os

from gi.repository import Gio, GLib

SNI_IFACE = "org.kde.StatusNotifierItem"
MENU_IFACE = "com.canonical.dbusmenu"
WATCHER_NAME = "org.kde.StatusNotifierWatcher"
WATCHER_PATH = "/StatusNotifierWatcher"
SNI_PATH = "/StatusNotifierItem"
MENU_PATH = "/StatusNotifierMenu"

SNI_XML = f"""
<node>
  <interface name="{SNI_IFACE}">
    <property name="Category" type="s" access="read"/>
    <property name="Id" type="s" access="read"/>
    <property name="Title" type="s" access="read"/>
    <property name="Status" type="s" access="read"/>
    <property name="IconName" type="s" access="read"/>
    <property name="IconThemePath" type="s" access="read"/>
    <property name="Menu" type="o" access="read"/>
    <property name="ItemIsMenu" type="b" access="read"/>
    <property name="ToolTip" type="(sa(iiay)ss)" access="read"/>
    <method name="Activate">
      <arg type="i" name="x" direction="in"/>
      <arg type="i" name="y" direction="in"/>
    </method>
    <method name="SecondaryActivate">
      <arg type="i" name="x" direction="in"/>
      <arg type="i" name="y" direction="in"/>
    </method>
    <method name="ContextMenu">
      <arg type="i" name="x" direction="in"/>
      <arg type="i" name="y" direction="in"/>
    </method>
    <method name="Scroll">
      <arg type="i" name="delta" direction="in"/>
      <arg type="s" name="orientation" direction="in"/>
    </method>
    <signal name="NewTitle"/>
    <signal name="NewIcon"/>
    <signal name="NewStatus"><arg type="s" name="status"/></signal>
    <signal name="NewToolTip"/>
  </interface>
</node>
"""

MENU_XML = f"""
<node>
  <interface name="{MENU_IFACE}">
    <property name="Version" type="u" access="read"/>
    <property name="TextDirection" type="s" access="read"/>
    <property name="Status" type="s" access="read"/>
    <property name="IconThemePath" type="as" access="read"/>
    <method name="GetLayout">
      <arg type="i" name="parentId" direction="in"/>
      <arg type="i" name="recursionDepth" direction="in"/>
      <arg type="as" name="propertyNames" direction="in"/>
      <arg type="u" name="revision" direction="out"/>
      <arg type="(ia{{sv}}av)" name="layout" direction="out"/>
    </method>
    <method name="GetGroupProperties">
      <arg type="ai" name="ids" direction="in"/>
      <arg type="as" name="propertyNames" direction="in"/>
      <arg type="a(ia{{sv}})" name="properties" direction="out"/>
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
    <signal name="LayoutUpdated">
      <arg type="u" name="revision"/>
      <arg type="i" name="parent"/>
    </signal>
  </interface>
</node>
"""


class TrayIcon:
    """Session-bus StatusNotifierItem tray controller for MiraBox Control."""

    def __init__(self, app_name, icon_name, icon_theme_path, on_activate, on_action, menu_items_fn):
        self._app_name = app_name
        self._icon_name = icon_name
        self._icon_theme_path = str(icon_theme_path or "")
        self._tooltip = app_name
        self._on_activate = on_activate
        self._on_action = on_action
        self._menu_items_fn = menu_items_fn
        self._bus = None
        self._bus_name = None
        self._name_owner_id = 0
        self._sni_reg_id = 0
        self._menu_reg_id = 0
        self._revision = 1
        self._active = False

    @property
    def active(self) -> bool:
        return self._active

    def start(self) -> bool:
        try:
            self._bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            has_watcher = self._bus.call_sync(
                "org.freedesktop.DBus",
                "/org/freedesktop/DBus",
                "org.freedesktop.DBus",
                "NameHasOwner",
                GLib.Variant("(s)", (WATCHER_NAME,)),
                None,
                Gio.DBusCallFlags.NONE,
                1500,
                None,
            ).unpack()[0]
            if not has_watcher:
                logging.info("StatusNotifierWatcher not available; tray icon skipped.")
                return False

            sni_info = Gio.DBusNodeInfo.new_for_xml(SNI_XML).lookup_interface(SNI_IFACE)
            menu_info = Gio.DBusNodeInfo.new_for_xml(MENU_XML).lookup_interface(MENU_IFACE)

            self._sni_reg_id = self._bus.register_object(
                SNI_PATH,
                sni_info,
                self._handle_sni_method,
                self._handle_sni_get_prop,
                None,
            )
            self._menu_reg_id = self._bus.register_object(
                MENU_PATH,
                menu_info,
                self._handle_menu_method,
                self._handle_menu_get_prop,
                None,
            )

            self._bus_name = f"org.kde.StatusNotifierItem-{os.getpid()}-1"
            self._name_owner_id = Gio.bus_own_name_on_connection(
                self._bus,
                self._bus_name,
                Gio.BusNameOwnerFlags.NONE,
                self._on_name_acquired,
                None,
            )
            self._active = True
            return True
        except Exception as exc:
            logging.warning("Could not register tray icon: %s", exc)
            self.stop()
            return False

    def _on_name_acquired(self, _conn, name):
        try:
            self._bus.call(
                WATCHER_NAME,
                WATCHER_PATH,
                WATCHER_NAME,
                "RegisterStatusNotifierItem",
                GLib.Variant("(s)", (name,)),
                None,
                Gio.DBusCallFlags.NONE,
                2000,
                None,
                None,
            )
        except Exception as exc:
            logging.warning("RegisterStatusNotifierItem failed: %s", exc)

    def stop(self):
        self._active = False
        if self._name_owner_id:
            try:
                Gio.bus_unown_name(self._name_owner_id)
            except Exception:
                pass
            self._name_owner_id = 0
        if self._bus is not None:
            for rid in (self._sni_reg_id, self._menu_reg_id):
                if rid:
                    try:
                        self._bus.unregister_object(rid)
                    except Exception:
                        pass
        self._sni_reg_id = 0
        self._menu_reg_id = 0

    def update_tooltip(self, text: str):
        self._tooltip = text or self._app_name
        if self._bus is not None and self._active:
            try:
                self._bus.emit_signal(None, SNI_PATH, SNI_IFACE, "NewToolTip", None)
            except Exception:
                pass

    def notify_menu_changed(self):
        self._revision += 1
        if self._bus is not None and self._active:
            try:
                self._bus.emit_signal(
                    None,
                    MENU_PATH,
                    MENU_IFACE,
                    "LayoutUpdated",
                    GLib.Variant("(ui)", (self._revision, 0)),
                )
            except Exception:
                pass

    def _handle_sni_get_prop(self, _conn, _sender, _path, _iface, prop_name):
        props = {
            "Category": GLib.Variant("s", "Hardware"),
            "Id": GLib.Variant("s", "mirabox-control"),
            "Title": GLib.Variant("s", self._app_name),
            "Status": GLib.Variant("s", "Active"),
            "IconName": GLib.Variant("s", self._icon_name),
            "IconThemePath": GLib.Variant("s", self._icon_theme_path),
            "Menu": GLib.Variant("o", MENU_PATH),
            "ItemIsMenu": GLib.Variant("b", False),
            "ToolTip": GLib.Variant("(sa(iiay)ss)", (self._icon_name, [], self._app_name, self._tooltip)),
        }
        return props.get(prop_name)

    def _handle_sni_method(self, _conn, _sender, _path, _iface, method_name, _params, invocation):
        if method_name == "Activate":
            if self._on_activate:
                GLib.idle_add(lambda: (self._on_activate(), False)[1])
        invocation.return_value(None)

    def _build_menu_entries(self):
        """Return ordered list of (id, action_key, label, is_sep)."""
        items = self._menu_items_fn() if self._menu_items_fn else []
        out = []
        for idx, (action_key, label) in enumerate(items, start=1):
            out.append((idx, action_key, label, action_key == "-"))
        return out

    def _menu_item_variant(self, item_id, label, is_sep):
        if is_sep:
            props = {"type": GLib.Variant("s", "separator")}
        else:
            props = {
                "label": GLib.Variant("s", label),
                "enabled": GLib.Variant("b", True),
                "visible": GLib.Variant("b", True),
            }
        return GLib.Variant("(ia{sv}av)", (item_id, props, []))

    def _handle_menu_get_prop(self, _conn, _sender, _path, _iface, prop_name):
        if prop_name == "Version":
            return GLib.Variant("u", 3)
        if prop_name == "TextDirection":
            return GLib.Variant("s", "ltr")
        if prop_name == "Status":
            return GLib.Variant("s", "normal")
        if prop_name == "IconThemePath":
            return GLib.Variant("as", [self._icon_theme_path] if self._icon_theme_path else [])
        return None

    def _handle_menu_method(self, _conn, _sender, _path, _iface, method_name, params, invocation):
        entries = self._build_menu_entries()
        if method_name == "GetLayout":
            children = [self._menu_item_variant(iid, lbl, sep) for iid, _k, lbl, sep in entries]
            root = (0, {"children-display": GLib.Variant("s", "submenu")}, children)
            invocation.return_value(GLib.Variant("(u(ia{sv}av))", (self._revision, root)))
        elif method_name == "GetGroupProperties":
            ids = set(params.unpack()[0])
            res = []
            for iid, _k, lbl, sep in entries:
                if not ids or iid in ids:
                    if sep:
                        res.append((iid, {"type": GLib.Variant("s", "separator")}))
                    else:
                        res.append((iid, {"label": GLib.Variant("s", lbl), "enabled": GLib.Variant("b", True), "visible": GLib.Variant("b", True)}))
            invocation.return_value(GLib.Variant("(a(ia{sv}))", (res,)))
        elif method_name == "GetProperty":
            iid, pname = params.unpack()
            for eid, _k, lbl, sep in entries:
                if eid == iid:
                    if pname == "label" and not sep:
                        invocation.return_value(GLib.Variant("(v)", (GLib.Variant("s", lbl),)))
                        return
                    if pname == "type" and sep:
                        invocation.return_value(GLib.Variant("(v)", (GLib.Variant("s", "separator"),)))
                        return
            invocation.return_value(GLib.Variant("(v)", (GLib.Variant("s", ""),)))
        elif method_name == "Event":
            iid, ev_id, _data, _ts = params.unpack()
            if ev_id == "clicked":
                for eid, key, _lbl, sep in entries:
                    if eid == iid and not sep and self._on_action:
                        GLib.idle_add(lambda k=key: (self._on_action(k), False)[1])
                        break
            invocation.return_value(None)
        elif method_name == "EventGroup":
            invocation.return_value(GLib.Variant("(ai)", ([],)))
        elif method_name == "AboutToShow":
            invocation.return_value(GLib.Variant("(b)", (True,)))
        elif method_name == "AboutToShowGroup":
            invocation.return_value(GLib.Variant("(aiai)", ([], [])))
        else:
            invocation.return_value(None)
