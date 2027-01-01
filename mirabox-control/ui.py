#!/usr/bin/env python3
"""MiraBox Control — GTK4 + Libadwaita 1.5 frontend (GNOME HIG).

Thin UI layer over core.py (profile IO, rendering, device connection, updates
and physical-key event queue). All UI state transitions run on the main
thread; background threads only touch the device/network and push events onto
a queue drained every 120 ms.
"""
from __future__ import annotations

import json
import logging
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

try:
    import gi
    gi.require_version("Gtk", "4.0")
    gi.require_version("Adw", "1")
    from gi.repository import Adw, Gdk, Gio, GLib, GObject, Gtk
except (ImportError, ValueError) as exc:
    raise ImportError("requisitos faltantes: gir1.2-gtk-4.0, gir1.2-adw-1") from exc

try:
    import core
    import i18n
    import tray
    import widgets
    from i18n import tr
except Exception as exc:
    raise ImportError(f"No se pudo importar core.py: {exc}") from exc

ASSET_DIR = core.ASSET_DIR
KEYS = core.KEYS
FUNCTIONS = core.FUNCTIONS
QUICK_ACTIONS = core.QUICK_ACTIONS
CATALOG = core.CATALOG
FUNCTION_ICONS = core.FUNCTION_ICONS
VALUE_HINTS = core.VALUE_HINTS
PRESETS = core.PRESETS
PRESET_ICONS = core.PRESET_ICONS

DEVICE_LABEL = "MiraBox HSV293S"
DEVICE_SUBTITLE = "VID 5548 / PID 6670"
TEENA_URL = "https://space.mirabox.net/"
GUIDE_URL = "https://mirabox.net/blogs/tutorial/beginner-s-guide-introduction-to-the-streamdock-software-interface"
REPO_URL = f"https://github.com/{core.GITHUB_REPO}/tree/main/mirabox-control"
TUTORIALS_DIR = core.APP_ROOT / "assets" / "tutorials"

CATEGORIES = ["Todas", "Widgets", "Navegación", "Sistema", "Multimedia", "Dispositivo", "Docker", "OBS Studio", "Git", "GNOME"]
CATEGORY_ICONS = {
    "Widgets": "preferences-system-time-symbolic",
    "Navegación": "view-grid-symbolic",
    "Sistema": "applications-system-symbolic",
    "Multimedia": "multimedia-player-symbolic",
    "Dispositivo": "input-gaming-symbolic",
    "Docker": "network-server-symbolic",
    "OBS Studio": "camera-video-symbolic",
    "Git": "emblem-synchronizing-symbolic",
    "GNOME": "computer-symbolic",
}
NO_VALUE_KINDS = {
    "none", "page_prev", "page_next", "brightness_up", "brightness_down",
    "media_play", "media_next", "media_prev", "volume_up", "volume_down",
    "mute", "mic_mute", "widget",
}
TITLE_POSITIONS = [("Arriba", "Top"), ("Abajo", "Bottom")]

# Surgical CSS: rely on Libadwaita 1.5 native widgets and semantic classes,
# unifying the accent color to blue across scales, switches, focus rings,
# suggested actions, and selections. Never override global `label`/`button`.
CSS_TEXT = """
@define-color accent_bg_color #3584e4;
@define-color accent_color #78aeed;
@define-color accent_fg_color #ffffff;

.app-sidebar {
    background-color: @sidebar_bg_color;
    border-color: alpha(@borders, 0.75);
}
.app-sidebar.left {
    border-right: 1px solid alpha(@borders, 0.75);
}
.app-sidebar.right {
    border-left: 1px solid alpha(@borders, 0.75);
}
list.navigation-sidebar {
    background-color: transparent;
}
list.navigation-sidebar > row.section-header-row {
    background-color: transparent;
    padding: 4px 2px 2px 2px;
    min-height: 0;
}
list.navigation-sidebar > row.section-header-row:hover {
    background-color: transparent;
}
.cat-header-btn {
    padding: 6px 8px;
    border-radius: 8px;
    min-height: 28px;
}
.cat-header-btn:hover {
    background-color: alpha(@view_fg_color, 0.06);
}
.cat-count {
    background-color: alpha(@view_fg_color, 0.08);
    color: alpha(@view_fg_color, 0.65);
    border-radius: 999px;
    padding: 0px 7px;
    font-size: 10px;
    font-weight: 700;
    min-height: 16px;
}
.section-kicker {
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.08em;
    opacity: 0.6;
}
.count-badge {
    background-color: alpha(@view_fg_color, 0.10);
    color: alpha(@view_fg_color, 0.80);
    border-radius: 999px;
    padding: 1px 8px;
    font-size: 11px;
    font-weight: 700;
    min-height: 18px;
}
.status-pill {
    background-color: alpha(@view_fg_color, 0.07);
    border: 1px solid alpha(@borders, 0.6);
    border-radius: 999px;
    padding: 3px 10px;
    font-size: 12px;
    font-weight: 600;
    min-height: 26px;
}
.status-dot {
    border-radius: 999px;
    min-width: 8px;
    min-height: 8px;
}
.status-dot.connected { background-color: #57e389; }
.status-dot.searching { background-color: #f8e45c; }
.status-dot.offline   { background-color: #f66151; }

.deck-bezel {
    background-color: #14161a;
    border: 1px solid #30353d;
    border-radius: 20px;
    padding: 18px;
    box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.06), inset 0 2px 8px rgba(0, 0, 0, 0.45), 0 14px 34px rgba(0, 0, 0, 0.30);
}
@keyframes tile-drop-pop {
    0%   { transform: scale(1.0); }
    40%  { transform: scale(1.09); box-shadow: 0 0 0 3px rgba(87, 227, 137, 0.55); }
    100% { transform: scale(1.0); }
}
@keyframes tile-hw-press {
    0%   { transform: scale(1.0); }
    30%  { transform: scale(0.91); border-color: #78aeed; box-shadow: 0 0 0 4px rgba(53, 132, 228, 0.55); }
    100% { transform: scale(1.0); }
}
@keyframes deck-slide-next {
    0%   { opacity: 0.42; transform: translateX(18px); }
    100% { opacity: 1.0; transform: translateX(0px); }
}
@keyframes deck-slide-prev {
    0%   { opacity: 0.42; transform: translateX(-18px); }
    100% { opacity: 1.0; transform: translateX(0px); }
}
@keyframes deck-fade-in {
    0%   { opacity: 0.42; transform: scale(0.985); }
    100% { opacity: 1.0; transform: scale(1.0); }
}
@keyframes inspector-fade {
    0%   { opacity: 0.72; }
    100% { opacity: 1.0; }
}
.tile-btn {
    background-color: #1b1e24;
    border: 2px solid #353b45;
    border-radius: 13px;
    padding: 2px;
    min-width: 88px;
    min-height: 88px;
    transition: border-color 140ms cubic-bezier(0.22, 1, 0.36, 1), box-shadow 140ms cubic-bezier(0.22, 1, 0.36, 1), transform 130ms cubic-bezier(0.22, 1, 0.36, 1);
}
.tile-btn:hover {
    border-color: #636b78;
    transform: scale(1.028);
}
.tile-btn:active {
    border-color: @accent_color;
}
.tile-btn.selected {
    border-color: @accent_color;
    box-shadow: 0 0 0 2px alpha(@accent_bg_color, 0.40);
}
.tile-btn.drop-hover {
    border-color: #57e389;
    box-shadow: 0 0 0 3px rgba(87, 227, 137, 0.42);
    transform: scale(1.055);
}
.tile-btn.dragging {
    opacity: 0.42;
    transform: scale(0.95);
}
.tile-btn.drop-pop {
    animation: tile-drop-pop 320ms cubic-bezier(0.22, 1, 0.36, 1);
}
.tile-btn.hw-press {
    animation: tile-hw-press 260ms cubic-bezier(0.22, 1, 0.36, 1);
}
.tile-btn image {
    border-radius: 10px;
}
.side-divider {
    background-color: rgba(255, 255, 255, 0.08);
    min-width: 1px;
    margin-left: 6px;
    margin-right: 6px;
}
.side-strip {
    padding-left: 2px;
}
.side-kicker {
    font-size: 9px;
    font-weight: 700;
    letter-spacing: 0.9px;
    opacity: 0.65;
    margin-bottom: 4px;
}
.side-tile-btn {
    background-color: #0b0d11;
    border: 1.5px solid #2b313a;
    border-radius: 12px;
    padding: 2px;
    min-width: 78px;
    min-height: 78px;
    transition: border-color 140ms cubic-bezier(0.22, 1, 0.36, 1), transform 130ms cubic-bezier(0.22, 1, 0.36, 1);
}
.side-tile-btn.is-empty {
    border-style: dashed;
    border-color: rgba(120, 174, 237, 0.45);
    background-color: rgba(120, 174, 237, 0.05);
}
.side-tile-btn:hover {
    border-color: @accent_color;
    transform: scale(1.03);
}
.side-tile-btn.drop-hover {
    border-color: #57e389;
    box-shadow: 0 0 0 3px rgba(87, 227, 137, 0.42);
    transform: scale(1.055);
}
.side-tile-btn.dragging {
    opacity: 0.42;
    transform: scale(0.95);
}
.side-tile-btn:active {
    transform: scale(0.96);
}
.side-tile-btn image {
    border-radius: 9px;
}
.side-empty-label {
    font-size: 10px;
    font-weight: 600;
    color: rgba(180, 198, 224, 0.85);
}
.side-edit-badge {
    background-color: rgba(15, 18, 24, 0.88);
    border: 1px solid rgba(255, 255, 255, 0.16);
    border-radius: 999px;
    padding: 3px;
    margin: 4px;
    opacity: 0;
    transition: opacity 140ms ease;
}
.side-tile-overlay:hover .side-edit-badge {
    opacity: 1;
}
.widget-alert-dot {
    min-width: 9px;
    min-height: 9px;
    border-radius: 999px;
    margin: 6px;
    background-color: #f5c211;
    border: 1.5px solid #0b0d11;
}
.widget-alert-dot.alerting {
    background-color: #f66151;
    box-shadow: 0 0 6px rgba(246, 97, 81, 0.85);
}
.swatch-btn {
    border-radius: 999px;
    min-width: 24px;
    min-height: 24px;
    padding: 0;
    border: 2px solid transparent;
}
.swatch-btn.active {
    border-color: #ffffff;
}
.deck-slide-next {
    animation: deck-slide-next 210ms cubic-bezier(0.22, 1, 0.36, 1);
}
.deck-slide-prev {
    animation: deck-slide-prev 210ms cubic-bezier(0.22, 1, 0.36, 1);
}
.deck-fade-in {
    animation: deck-fade-in 210ms cubic-bezier(0.22, 1, 0.36, 1);
}
.inspector-fade {
    animation: inspector-fade 150ms ease;
}
/* ---- Modern dropdowns (Gtk.DropDown + Adw.ComboRow + popovers) ---- */
dropdown > button.toggle {
    background-color: rgba(255, 255, 255, 0.055);
    border: 1px solid rgba(255, 255, 255, 0.12);
    border-radius: 10px;
    padding: 5px 10px 5px 12px;
    min-height: 32px;
    box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.04);
    transition: background-color 140ms ease, border-color 140ms ease, box-shadow 140ms ease;
}
dropdown > button.toggle:hover {
    background-color: rgba(120, 174, 237, 0.12);
    border-color: rgba(120, 174, 237, 0.48);
}
dropdown > button.toggle:checked,
dropdown > button.toggle:focus-visible {
    background-color: rgba(53, 132, 228, 0.16);
    border-color: @accent_color;
    box-shadow: 0 0 0 3px rgba(53, 132, 228, 0.24);
}
dropdown > button.toggle arrow {
    opacity: 0.72;
    margin-left: 6px;
    transition: -gtk-icon-transform 180ms cubic-bezier(0.22, 1, 0.36, 1), opacity 140ms ease;
    -gtk-icon-transform: rotate(0deg);
}
dropdown > button.toggle:hover arrow,
dropdown > button.toggle:checked arrow {
    opacity: 1.0;
    color: @accent_color;
}
dropdown > button.toggle:checked arrow {
    -gtk-icon-transform: rotate(180deg);
}

row.combo {
    transition: background-color 140ms ease;
}
row.combo:hover {
    background-color: rgba(255, 255, 255, 0.035);
}
row.combo > box.header > box.suffixes {
    background-color: rgba(255, 255, 255, 0.055);
    border: 1px solid rgba(255, 255, 255, 0.11);
    border-radius: 9px;
    padding: 2px 6px 2px 10px;
    margin-top: 7px;
    margin-bottom: 7px;
    min-height: 28px;
    transition: background-color 140ms ease, border-color 140ms ease, box-shadow 140ms ease;
}
row.combo:hover > box.header > box.suffixes {
    background-color: rgba(120, 174, 237, 0.12);
    border-color: rgba(120, 174, 237, 0.45);
}
row.combo:focus-within > box.header > box.suffixes {
    border-color: @accent_color;
    box-shadow: 0 0 0 2px rgba(53, 132, 228, 0.22);
}
row.combo listview.view.inline {
    background-color: transparent;
}
row.combo image.dropdown-arrow {
    opacity: 0.72;
    margin-left: 4px;
    color: @view_fg_color;
    transition: -gtk-icon-transform 180ms cubic-bezier(0.22, 1, 0.36, 1), color 140ms ease, opacity 140ms ease;
    -gtk-icon-transform: rotate(0deg);
}
row.combo:hover image.dropdown-arrow {
    opacity: 1.0;
    color: @accent_color;
}

dropdown > popover.menu > contents,
row.combo popover.menu > contents {
    background-color: #1c1f26;
    border: 1px solid rgba(255, 255, 255, 0.13);
    border-radius: 14px;
    padding: 6px;
    box-shadow: 0 16px 40px rgba(0, 0, 0, 0.56), 0 2px 8px rgba(0, 0, 0, 0.32);
}
dropdown > popover.menu entry.search,
row.combo popover.menu entry.combo-searchbar.search {
    background-color: rgba(255, 255, 255, 0.06);
    border: 1px solid rgba(255, 255, 255, 0.11);
    border-radius: 9px;
    padding: 2px 8px;
    margin: 2px 2px 6px 2px;
    min-height: 30px;
}
dropdown > popover.menu entry.search:focus-within,
row.combo popover.menu entry.combo-searchbar.search:focus-within {
    border-color: @accent_color;
    box-shadow: 0 0 0 2px rgba(53, 132, 228, 0.24);
}
dropdown > popover.menu listview.view,
row.combo popover.menu listview.view {
    background-color: transparent;
    padding: 1px;
}
dropdown > popover.menu listview.view > row,
row.combo popover.menu listview.view > row {
    border-radius: 9px;
    padding: 7px 10px;
    margin: 1px 0;
    min-height: 30px;
    transition: background-color 110ms ease, color 110ms ease;
}
dropdown > popover.menu listview.view > row:hover,
row.combo popover.menu listview.view > row:hover {
    background-color: rgba(120, 174, 237, 0.16);
}
dropdown > popover.menu listview.view > row:selected,
row.combo popover.menu listview.view > row:selected {
    background-color: rgba(53, 132, 228, 0.26);
    color: #ffffff;
}
dropdown > popover.menu listview.view > row image,
row.combo popover.menu listview.view > row image {
    color: @accent_color;
}
dropdown > popover.menu separator,
row.combo popover.menu separator {
    background-color: rgba(255, 255, 255, 0.08);
    margin: 4px 6px;
}
.tutorial-gif-frame {
    background-color: #14171c;
    border: 1px solid rgba(255, 255, 255, 0.12);
    border-radius: 14px;
    padding: 4px;
    box-shadow: 0 10px 26px rgba(0, 0, 0, 0.35);
}
.tutorial-sidebar {
    background-color: @sidebar_bg_color;
    border-right: 1px solid alpha(@borders, 0.75);
}
.cat-chevron {
    transition: -gtk-icon-transform 180ms cubic-bezier(0.22, 1, 0.36, 1);
    -gtk-icon-transform: rotate(0deg);
}
.cat-chevron.expanded {
    -gtk-icon-transform: rotate(90deg);
}
.action-row {
    border-radius: 8px;
    padding: 4px 2px 4px 12px;
    transition: background-color 120ms ease;
}
.action-row:hover {
    background-color: alpha(@view_fg_color, 0.06);
}
list.navigation-sidebar > row.cat-group-row {
    background-color: transparent;
    padding: 0;
    min-height: 0;
}
list.navigation-sidebar > row.cat-group-row:hover {
    background-color: transparent;
}

.inspector-card {
    padding: 14px;
    border-radius: 14px;
}
.icon-preview-btn {
    background-color: #181b20;
    border: 1px solid alpha(@borders, 0.85);
    border-radius: 12px;
    padding: 6px;
    min-width: 84px;
    min-height: 84px;
}
.icon-preview-btn:hover {
    border-color: @accent_color;
}
.page-chip {
    background-color: alpha(@view_fg_color, 0.08);
    border-radius: 999px;
    padding: 2px 10px;
    font-size: 11px;
    font-weight: 600;
    opacity: 0.85;
}
.footer-bar {
    background-color: @headerbar_bg_color;
    border-top: 1px solid alpha(@borders, 0.6);
    padding: 3px 12px;
    min-height: 26px;
}
.footer-text {
    font-size: 11px;
    opacity: 0.72;
}
.preview-cell {
    background-color: #1a1d22;
    border: 1px solid #343942;
    border-radius: 12px;
    padding: 6px 4px;
}
.preview-num {
    font-size: 9px;
    font-weight: 700;
    opacity: 0.45;
}
.preview-label {
    font-size: 10px;
    font-weight: 600;
}
.req-chip {
    background-color: alpha(@accent_bg_color, 0.16);
    color: @accent_color;
    border-radius: 999px;
    padding: 3px 11px;
    font-size: 11px;
    font-weight: 600;
}
.flow-editor textview {
    font-family: monospace;
    font-size: 12px;
    padding: 12px;
    background-color: @view_bg_color;
}
.flow-chip {
    border-radius: 999px;
    padding: 2px 12px;
    min-height: 26px;
    font-size: 12px;
}

/* Startup splash animation (pure GTK4 GPU-accelerated CSS, zero extra deps) */
@keyframes splash-tile-in {
    0%   { opacity: 0.0; transform: scale(0.84); }
    100% { opacity: 1.0; transform: scale(1.0); }
}
@keyframes splash-led-on {
    0%   { opacity: 0.25; transform: scale(0.5); box-shadow: 0 0 0 0 rgba(84, 169, 232, 0.0); }
    65%  { opacity: 1.0; transform: scale(1.22); box-shadow: 0 0 12px 3px rgba(84, 169, 232, 0.65); }
    100% { opacity: 1.0; transform: scale(1.0); box-shadow: 0 0 8px 1px rgba(84, 169, 232, 0.42); }
}
@keyframes splash-key-lit {
    0%   { opacity: 0.22; transform: scale(0.58); box-shadow: 0 0 0 0 rgba(108, 183, 239, 0.0); }
    60%  { opacity: 1.0; transform: scale(1.12); box-shadow: 0 0 10px 2px rgba(108, 183, 239, 0.55); }
    100% { opacity: 1.0; transform: scale(1.0); box-shadow: 0 0 0 0 rgba(108, 183, 239, 0.0); }
}
@keyframes splash-key-dark {
    0%   { opacity: 0.22; transform: scale(0.58); }
    65%  { opacity: 1.0; transform: scale(1.08); }
    100% { opacity: 1.0; transform: scale(1.0); }
}
@keyframes splash-sheen {
    0%   { opacity: 0.0; transform: translateX(-160px) rotate(-25deg); }
    35%  { opacity: 1.0; }
    100% { opacity: 0.0; transform: translateX(180px) rotate(-25deg); }
}
@keyframes splash-text-up {
    0%   { opacity: 0.0; transform: translateY(14px); }
    100% { opacity: 1.0; transform: translateY(0px); }
}
@keyframes splash-exit {
    0%   { opacity: 1.0; }
    100% { opacity: 0.0; }
}
@keyframes splash-content-exit {
    0%   { transform: scale(1.0); }
    100% { transform: scale(1.04); }
}
.splash-root {
    background-color: #14161a;
    background-image: radial-gradient(circle at 50% 44%, rgba(53, 132, 228, 0.22) 0%, rgba(53, 132, 228, 0.05) 38%, rgba(20, 22, 26, 0.0) 68%);
}
.splash-logo-tile {
    background: linear-gradient(135deg, #2f353c 0%, #181a1d 100%);
    border: 2px solid #3e444b;
    border-radius: 30px;
    box-shadow: 0 18px 44px rgba(0, 0, 0, 0.55), 0 0 0 1px rgba(255, 255, 255, 0.03) inset;
    min-width: 124px;
    min-height: 124px;
    animation: splash-tile-in 340ms cubic-bezier(0.22, 1, 0.36, 1) forwards;
}
.splash-led {
    background-color: #54a9e8;
    border-radius: 999px;
    min-width: 10px;
    min-height: 10px;
    opacity: 0.25;
    animation: splash-led-on 360ms cubic-bezier(0.22, 1, 0.36, 1) 90ms forwards;
}
.splash-key {
    background: linear-gradient(180deg, #6cb7ef 0%, #3584e4 100%);
    border-radius: 3.5px;
    min-width: 14px;
    min-height: 17px;
    opacity: 0.22;
    animation-name: splash-key-lit;
    animation-duration: 340ms;
    animation-timing-function: cubic-bezier(0.22, 1, 0.36, 1);
    animation-fill-mode: forwards;
}
.splash-key.dark {
    background: #3e444b;
    animation-name: splash-key-dark;
}
.splash-key.d0 { animation-delay: 120ms; }
.splash-key.d1 { animation-delay: 195ms; }
.splash-key.d2 { animation-delay: 270ms; }
.splash-key.d3 { animation-delay: 345ms; }
.splash-key.d4 { animation-delay: 420ms; }
.splash-key.d5 { animation-delay: 495ms; }
.splash-key.d6 { animation-delay: 570ms; }
.splash-sheen {
    background: linear-gradient(90deg, rgba(255,255,255,0) 0%, rgba(255,255,255,0.22) 50%, rgba(255,255,255,0) 100%);
    min-width: 44px;
    min-height: 220px;
    opacity: 0.0;
    animation: splash-sheen 650ms cubic-bezier(0.4, 0, 0.2, 1) 660ms forwards;
}
.splash-title {
    font-size: 28px;
    font-weight: 800;
    color: #f4f6f9;
    letter-spacing: -0.02em;
    opacity: 0.0;
    animation: splash-text-up 440ms cubic-bezier(0.22, 1, 0.36, 1) 240ms forwards;
}
.splash-subtitle {
    font-size: 12px;
    font-weight: 600;
    letter-spacing: 0.06em;
    color: rgba(228, 230, 232, 0.56);
    opacity: 0.0;
    animation: splash-text-up 380ms cubic-bezier(0.22, 1, 0.36, 1) 420ms forwards;
}
@keyframes splash-fade-in {
    0%   { opacity: 0.0; }
    100% { opacity: 1.0; }
}
.splash-bar-track {
    background-color: rgba(255, 255, 255, 0.10);
    border-radius: 999px;
    min-width: 176px;
    min-height: 3px;
    opacity: 0.0;
    animation: splash-fade-in 300ms ease 260ms forwards;
}
@keyframes splash-bar-fill {
    0%   { transform: translateX(-176px); }
    100% { transform: translateX(0px); }
}
.splash-bar-fill {
    background: linear-gradient(90deg, #3584e4 0%, #78aeed 100%);
    border-radius: 999px;
    min-width: 176px;
    min-height: 3px;
    transform: translateX(-176px);
    animation: splash-bar-fill 1950ms cubic-bezier(0.4, 0, 0.2, 1) 220ms forwards;
}
.splash-status {
    font-size: 11.5px;
    font-weight: 500;
    color: rgba(228, 230, 232, 0.62);
    opacity: 0.0;
    animation: splash-fade-in 320ms ease 360ms forwards;
}
.splash-root.exiting {
    animation: splash-exit 420ms cubic-bezier(0.4, 0, 0.2, 1) forwards;
}
.splash-root.exiting .splash-stage {
    animation: splash-content-exit 420ms cubic-bezier(0.4, 0, 0.2, 1) forwards;
}
"""


def add_css():
    provider = Gtk.CssProvider()
    if hasattr(provider, "load_from_string"):
        provider.load_from_string(CSS_TEXT)
    else:
        provider.load_from_data(CSS_TEXT.encode("utf-8"))
    Gtk.StyleContext.add_provider_for_display(
        Gdk.Display.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
    )


def set_dark_theme():
    try:
        Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.FORCE_DARK)
    except Exception:
        pass


def _box(horizontal=False, spacing=0):
    orient = Gtk.Orientation.HORIZONTAL if horizontal else Gtk.Orientation.VERTICAL
    return Gtk.Box(orientation=orient, spacing=spacing)


def _label(text, cls=None, xalign=None):
    lbl = Gtk.Label(label=text)
    if cls:
        for c in cls.split():
            lbl.add_css_class(c)
    if xalign is not None:
        lbl.set_xalign(xalign)
    return lbl


def _enable_combo_search(combo):
    """Enable instant live search inside Adw.ComboRow / Gtk.DropDown popovers."""
    try:
        combo.set_expression(Gtk.PropertyExpression.new(Gtk.StringObject, None, "string"))
        combo.set_enable_search(True)
    except Exception:
        pass


def _github_icon_widget(size=16):
    p = core.ASSET_DIR / "github-symbolic.svg"
    if p.is_file():
        img = Gtk.Image.new_from_file(str(p))
        img.set_pixel_size(size)
        return img
    img = Gtk.Image.new_from_icon_name("web-browser-symbolic")
    img.set_pixel_size(size)
    return img


class AnimatedGifView:
    """Zero-dependency GIF animator for GTK4 using Pillow frames + Gdk.MemoryTexture."""

    def __init__(self, gif_path, width=560, height=290):
        self.picture = Gtk.Picture()
        self.picture.set_can_shrink(True)
        self.picture.set_size_request(width, height)
        self.picture.set_content_fit(Gtk.ContentFit.CONTAIN)
        self._frames = []
        self._durations = []
        self._idx = 0
        self._timer_id = None
        self._playing = True
        self._load(gif_path)

    def _load(self, gif_path):
        try:
            from PIL import Image, ImageSequence
            with Image.open(gif_path) as im:
                for frame in ImageSequence.Iterator(im):
                    rgba = frame.convert("RGBA")
                    w, h = rgba.size
                    raw = rgba.tobytes()
                    tex = Gdk.MemoryTexture.new(
                        w, h, Gdk.MemoryFormat.R8G8B8A8, GLib.Bytes.new(raw), w * 4
                    )
                    dur = int(frame.info.get("duration") or im.info.get("duration") or 700)
                    self._frames.append(tex)
                    self._durations.append(max(80, min(5000, dur)))
            if self._frames:
                self.picture.set_paintable(self._frames[0])
        except Exception as exc:
            logging.warning("Failed to load tutorial GIF %s: %s", gif_path, exc)

    def start(self):
        self.stop()
        if len(self._frames) <= 1 or not self._playing:
            return
        self._schedule_next()

    def _schedule_next(self):
        delay = self._durations[self._idx]
        def tick():
            self._timer_id = None
            if not self._playing or not self._frames:
                return False
            self._idx = (self._idx + 1) % len(self._frames)
            self.picture.set_paintable(self._frames[self._idx])
            self._schedule_next()
            return False
        self._timer_id = GLib.timeout_add(delay, tick)

    def toggle(self):
        self._playing = not self._playing
        if self._playing:
            self.start()
        else:
            self.stop()
        return self._playing

    def stop(self):
        if self._timer_id is not None:
            try:
                GLib.source_remove(self._timer_id)
            except Exception:
                pass
            self._timer_id = None


def _icon_button(icon_name, tooltip, on_click, css_classes=None):
    btn = Gtk.Button.new_from_icon_name(icon_name)
    btn.set_tooltip_text(tooltip)
    classes = ["flat"] if css_classes is None else css_classes
    for c in classes:
        btn.add_css_class(c)
    btn.connect("clicked", lambda *_a: on_click())
    return btn


def _clear_listbox(listbox):
    children = []
    child = listbox.get_first_child()
    while child is not None:
        children.append(child)
        child = child.get_next_sibling()
    for c in children:
        try:
            listbox.remove(c)
        except Exception:
            pass


def _clear_box(box):
    children = []
    child = box.get_first_child()
    while child is not None:
        children.append(child)
        child = child.get_next_sibling()
    for c in children:
        try:
            box.remove(c)
        except Exception:
            pass


# ----------------------------------------------------------------------
# Startup splash animation (native GTK4 widgets + GPU-accelerated CSS)
# ----------------------------------------------------------------------
SPLASH_HOLD_MS = 2200
SPLASH_EXIT_MS = 420
_DARK_LOGO_KEYS = {(2, 0), (4, 1)}


def _animations_enabled():
    try:
        settings = Gtk.Settings.get_default()
        if settings is not None:
            return bool(settings.get_property("gtk-enable-animations"))
    except Exception:
        pass
    return True


class SplashOverlay:
    """Animated MiraBox Control logo + title splash using pure GTK4 CSS keyframes."""

    def __init__(self, overlay, on_finished=None):
        self._overlay = overlay
        self._on_finished = on_finished
        self._done = False
        self._exit_timer = None
        self._remove_timer = None

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        root.add_css_class("splash-root")
        root.set_hexpand(True)
        root.set_vexpand(True)
        root.set_can_target(True)
        root.set_focusable(True)

        stage = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        stage.add_css_class("splash-stage")
        stage.set_halign(Gtk.Align.CENTER)
        stage.set_valign(Gtk.Align.CENTER)
        stage.set_hexpand(True)
        stage.set_vexpand(True)

        # Animated hardware logo tile mirroring assets/mirabox-control.svg
        tile_overlay = Gtk.Overlay()
        tile_overlay.add_css_class("splash-logo-tile")
        tile_overlay.set_halign(Gtk.Align.CENTER)
        tile_overlay.set_valign(Gtk.Align.CENTER)
        tile_overlay.set_overflow(Gtk.Overflow.HIDDEN)

        tile_inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        tile_inner.set_margin_top(16)
        tile_inner.set_margin_bottom(18)
        tile_inner.set_margin_start(15)
        tile_inner.set_margin_end(15)
        tile_inner.set_halign(Gtk.Align.CENTER)
        tile_inner.set_valign(Gtk.Align.CENTER)

        led_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        led = Gtk.Box()
        led.add_css_class("splash-led")
        led.set_halign(Gtk.Align.START)
        led.set_margin_start(6)
        led_row.append(led)
        tile_inner.append(led_row)

        grid = Gtk.Grid()
        grid.set_column_spacing(5)
        grid.set_row_spacing(6)
        grid.set_halign(Gtk.Align.CENTER)
        for row in range(3):
            for col in range(5):
                key = Gtk.Box()
                key.add_css_class("splash-key")
                key.add_css_class(f"d{col + row}")
                if (col, row) in _DARK_LOGO_KEYS:
                    key.add_css_class("dark")
                grid.attach(key, col, row, 1, 1)
        tile_inner.append(grid)
        tile_overlay.set_child(tile_inner)

        sheen = Gtk.Box()
        sheen.add_css_class("splash-sheen")
        sheen.set_can_target(False)
        sheen.set_halign(Gtk.Align.CENTER)
        sheen.set_valign(Gtk.Align.CENTER)
        tile_overlay.add_overlay(sheen)

        stage.append(tile_overlay)

        # Title & subtitle
        title = Gtk.Label(label=core.APP_NAME)
        title.add_css_class("splash-title")
        title.set_margin_top(26)
        stage.append(title)

        subtitle = Gtk.Label(label="HSV293S · STREAM DOCK 293S")
        subtitle.add_css_class("splash-subtitle")
        subtitle.set_margin_top(6)
        stage.append(subtitle)

        # Minimal loading bar
        bar_track = Gtk.Box()
        bar_track.add_css_class("splash-bar-track")
        bar_track.set_halign(Gtk.Align.CENTER)
        bar_track.set_margin_top(22)
        bar_track.set_overflow(Gtk.Overflow.HIDDEN)

        bar_fill = Gtk.Box()
        bar_fill.add_css_class("splash-bar-fill")
        bar_track.append(bar_fill)
        stage.append(bar_track)

        self._status_label = Gtk.Label(label=tr("Iniciando…"))
        self._status_label.add_css_class("splash-status")
        self._status_label.set_margin_top(12)
        stage.append(self._status_label)

        root.append(stage)
        self.widget = root

        # Click or any key skips the splash immediately
        click = Gtk.GestureClick.new()
        click.connect("pressed", lambda *_a: self.finish())
        root.add_controller(click)

        key_ctrl = Gtk.EventControllerKey.new()
        key_ctrl.connect("key-pressed", lambda *_a: (self.finish() or True))
        root.add_controller(key_ctrl)

        self._overlay.add_overlay(root)
        self._exit_timer = GLib.timeout_add(SPLASH_HOLD_MS, self._begin_exit)

    def set_status(self, text):
        if not self._done and self._status_label is not None:
            self._status_label.set_text(text)

    def _begin_exit(self):
        self._exit_timer = None
        if self._done:
            return False
        self.widget.add_css_class("exiting")
        self._remove_timer = GLib.timeout_add(SPLASH_EXIT_MS, self._complete)
        return False

    def _complete(self):
        self._remove_timer = None
        self.finish()
        return False

    def finish(self):
        if self._done:
            return
        self._done = True
        if self._exit_timer is not None:
            try:
                GLib.source_remove(self._exit_timer)
            except Exception:
                pass
            self._exit_timer = None
        if self._remove_timer is not None:
            try:
                GLib.source_remove(self._remove_timer)
            except Exception:
                pass
            self._remove_timer = None
        try:
            self._overlay.remove_overlay(self.widget)
        except Exception:
            pass
        if self._on_finished is not None:
            cb = self._on_finished
            self._on_finished = None
            cb()


class MiraBoxApp:
    def __init__(self, app):
        self.app = app
        self.events = queue.Queue()
        self.tracker = core.KeyEventTracker(debounce=0.25)
        self._wake_tracker = core.KeyEventTracker(debounce=0.15)
        self.data = core.load_profile()
        i18n.set_language(self.data["settings"].get("language", "auto"))
        self.selected_key = 1
        self._loading_props = False
        self.device = None
        self._running = False
        self._upload_timer = None
        self._clipboard_key = None
        self._drag_function = None
        self._drag_widget_type = None
        self._drag_source_key = None
        self._drag_source_side = None
        self.win = None
        self.tiles = {}
        self.tile_images = {}
        self.tile_alert_dots = {}
        self.side_tiles = {}
        self.side_images = {}
        self.side_empty_boxes = {}
        self.side_alert_dots = {}
        self._active_device_profile = dict(core.DEFAULT_DEVICE_PROFILE)
        self._side_sigs = {}
        self._key_widget_sigs = {}
        self._side_timer_id = None
        self._widget_collector = widgets.WidgetCollector()
        self._alert_tracker = widgets.AlertTracker()
        self._blink_phase = False
        self._side_poll_started = False
        self._side_poll_event = threading.Event()
        self._side_poll_force_weather = False
        self._side_poll_lock = threading.Lock()
        self._side_upload_lock = threading.Lock()
        self._pending_side_uploads = {}
        self._pending_key_uploads = {}
        self._side_upload_active = False
        self._scene_rows = []
        self._scene_row_names = []
        self.visible_functions = []
        self._row_to_function = {}
        self._category_widgets = {}
        self._expanded_groups = {"Widgets", "Navegación", "Sistema"}
        self._pulse_timers = {}
        self._pending_update = None
        self._update_busy = False
        self._update_banner = None
        self._toast_overlay = None
        self._splash_overlay = None
        self._splash = None
        self._active_file_dialog = None
        self._status_text = "Listo"
        self._action_queue = queue.Queue()
        self._action_worker_started = False
        self._asleep = False
        self._sleep_timer_id = None
        self._sleep_deadline = 0.0
        self._last_activity_ts = time.monotonic()
        self._idle_sleep_id = None
        self._tray = None
        self._quitting = False
        self._tray_notified = False

        # Ordered action list for Adw.ComboRow ("none" at index 0)
        self._kind_list = ["none", *[kind for _g, _l, kind in FUNCTIONS]]
        self._kind_labels = [tr("Sin acción"), *[tr(label) for _g, label, _k in FUNCTIONS]]
        self._kind_to_label = dict(zip(self._kind_list, self._kind_labels))

        # Dialog preview refs
        self._preset_cells = []
        self._preset_icons = []
        self._preset_index = 0
        self._preset_title_widget = None
        self._preset_desc_widget = None
        self._preset_req_widget = None

    # ------------------------------------------------------------------
    # application lifecycle
    # ------------------------------------------------------------------
    def start(self):
        if self.win is not None:
            self.show_window()
            return
        add_css()
        set_dark_theme()
        self._running = True
        self._build_window()
        self._refresh_all()
        self._start_tray()
        if not self.data["settings"].get("start_minimized", False):
            self.win.present()
        GLib.timeout_add(120, self._drain_events)
        GLib.timeout_add(300, self._maybe_minimize)
        GLib.timeout_add(200, self._start_connect)
        GLib.timeout_add(150, self._maybe_check_updates)
        GLib.timeout_add(5000, self._check_app_scene)
        GLib.timeout_add_seconds(6 * 3600, self._periodic_update_check)
        if self._idle_sleep_id is None:
            self._idle_sleep_id = GLib.timeout_add_seconds(1, self._check_idle_sleep)
        if self._side_timer_id is None:
            self._side_timer_id = GLib.timeout_add_seconds(1, self._tick_side_widgets)
        if not self._side_poll_started:
            self._side_poll_started = True
            threading.Thread(target=self._side_poll_loop, daemon=True).start()
        self._side_poll_event.set()
        if not self._action_worker_started:
            self._action_worker_started = True
            threading.Thread(target=self._action_worker, daemon=True).start()

    def show_window(self):
        if self.win is not None:
            self.win.set_visible(True)
            self.win.present()

    def _start_tray(self):
        if self._tray is not None:
            return
        try:
            self._tray = tray.TrayIcon(
                app_name=core.APP_NAME,
                icon_name="mirabox-control",
                icon_theme_path=str(core.APP_ROOT / "assets"),
                on_activate=self.show_window,
                on_action=self._on_tray_action,
                menu_items_fn=self._tray_menu_items,
            )
            self._tray.start()
        except Exception as exc:
            logging.warning("Tray startup skipped: %s", exc)
            self._tray = None

    def _tray_menu_items(self):
        sleep_label = tr("Despertar MiraBox") if self._asleep else tr("Modo reposo")
        return [
            ("show", tr("Mostrar MiraBox Control")),
            ("toggle_sleep", sleep_label),
            ("reconnect", tr("Reconectar dispositivo")),
            ("-", ""),
            ("quit", tr("Salir")),
        ]

    def _on_tray_action(self, key):
        if key == "show":
            self.show_window()
        elif key == "toggle_sleep":
            if self._asleep:
                self.wake_device()
            else:
                self.sleep_device()
        elif key == "reconnect":
            self._on_reconnect()
        elif key == "quit":
            self._quit_app()

    def _maybe_minimize(self):
        if self.win is not None and self.data["settings"].get("start_minimized"):
            if self._tray is not None and self._tray.active and self.data["settings"].get("minimize_to_tray", True):
                self.win.set_visible(False)
            else:
                try:
                    self.win.minimize()
                except Exception:
                    pass
        return False

    def _start_connect(self):
        threading.Thread(target=self._connect, daemon=True).start()
        return False

    def _quit_app(self):
        self._quitting = True
        self._running = False
        self._cancel_sleep_timer(notify=False)
        if self._idle_sleep_id is not None:
            try:
                GLib.source_remove(self._idle_sleep_id)
            except Exception:
                pass
            self._idle_sleep_id = None
        if self._side_timer_id is not None:
            try:
                GLib.source_remove(self._side_timer_id)
            except Exception:
                pass
            self._side_timer_id = None
        self._side_poll_event.set()
        for tid in list(self._pulse_timers.values()):
            try:
                GLib.source_remove(tid)
            except Exception:
                pass
        self._pulse_timers.clear()
        if self._splash is not None:
            self._splash.finish()
        if self._tray is not None:
            self._tray.stop()
            self._tray = None
        self._action_queue.put(None)
        self._close_device(restore_boot=True)
        try:
            self.app.quit()
        except Exception:
            pass

    def _on_shutdown(self):
        self._running = False
        if self._tray is not None:
            self._tray.stop()
            self._tray = None
        self._action_queue.put(None)
        self._close_device(restore_boot=True)

    # ------------------------------------------------------------------
    # main window (Adw.ApplicationWindow + ToolbarView + HeaderBar)
    # ------------------------------------------------------------------
    def _build_window(self):
        win = Adw.ApplicationWindow(application=self.app, title=core.APP_NAME)
        win.set_default_size(1340, 820)
        win.set_size_request(980, 620)
        self.win = win

        toolbar_view = Adw.ToolbarView()
        toolbar_view.add_top_bar(self._build_header_bar())

        self._update_banner = Adw.Banner()
        self._update_banner.set_revealed(False)
        self._update_banner.connect("button-clicked", lambda *_a: self._apply_pending_update())
        toolbar_view.add_top_bar(self._update_banner)

        content_root = _box()
        content_root.set_hexpand(True)
        content_root.set_vexpand(True)
        content_root.append(self._build_body())
        content_root.append(self._build_footer_bar())

        self._toast_overlay = Adw.ToastOverlay()
        self._toast_overlay.set_child(content_root)
        toolbar_view.set_content(self._toast_overlay)

        self._splash_overlay = Gtk.Overlay()
        self._splash_overlay.set_child(toolbar_view)
        win.set_content(self._splash_overlay)
        win.connect("close-request", self._on_close)

        show_splash = (
            self.data["settings"].get("show_splash_animation", True)
            and not self.data["settings"].get("start_minimized", False)
            and _animations_enabled()
        )
        if show_splash:
            self._splash = SplashOverlay(
                self._splash_overlay,
                on_finished=lambda: setattr(self, "_splash", None),
            )

    def _build_header_bar(self):
        hb = Adw.HeaderBar()
        self._window_title = Adw.WindowTitle(title=core.APP_NAME, subtitle=DEVICE_LABEL)
        hb.set_title_widget(self._window_title)

        # Left: compact live connection status pill
        self.status_pill = _box(horizontal=True, spacing=7)
        self.status_pill.add_css_class("status-pill")
        self.status_pill.set_valign(Gtk.Align.CENTER)
        self.status_pill.set_tooltip_text(f"{DEVICE_LABEL} · {DEVICE_SUBTITLE}")

        self.pill_spinner = Gtk.Spinner()
        self.pill_spinner.set_size_request(12, 12)
        self.pill_spinner.start()
        self.pill_dot = Gtk.Box()
        self.pill_dot.add_css_class("status-dot")
        self.pill_dot.add_css_class("searching")
        self.pill_dot.set_valign(Gtk.Align.CENTER)
        self.pill_dot.set_visible(False)

        self.pill_text = _label(tr("Buscando…"))
        self.pill_text.set_valign(Gtk.Align.CENTER)
        self.status_pill.append(self.pill_spinner)
        self.status_pill.append(self.pill_dot)
        self.status_pill.append(self.pill_text)
        hb.pack_start(self.status_pill)

        # Right: primary menu + preferences + reconnect (native window controls auto-added)
        menu_btn = Gtk.MenuButton()
        menu_btn.set_icon_name("open-menu-symbolic")
        menu_btn.set_tooltip_text(tr("Menú principal"))
        menu_btn.set_primary(True)
        menu_btn.set_popover(self._build_app_menu())
        hb.pack_end(menu_btn)

        hb.pack_end(_icon_button("emblem-system-symbolic", tr("Ajustes"), self._open_settings))
        hb.pack_end(_icon_button("help-contents-symbolic", tr("Manual y tutoriales"), self._open_tutorial_dialog))
        gh_btn = Gtk.Button()
        gh_btn.add_css_class("flat")
        gh_btn.set_tooltip_text(tr("Ver repositorio en GitHub"))
        gh_btn.set_child(_github_icon_widget(16))
        gh_btn.connect("clicked", lambda *_a: webbrowser.open(REPO_URL))
        hb.pack_end(gh_btn)
        hb.pack_end(_icon_button("view-refresh-symbolic", tr("Reconectar dispositivo"), self._on_reconnect))
        return hb

    def _build_app_menu(self):
        pop = Gtk.Popover()
        pop.set_has_arrow(True)
        box = _box(spacing=2)
        box.set_margin_top(6)
        box.set_margin_bottom(6)
        box.set_margin_start(6)
        box.set_margin_end(6)

        def add_item(text, handler, icon_name=None):
            btn = Gtk.Button()
            btn.add_css_class("flat")
            row = _box(horizontal=True, spacing=8)
            if icon_name:
                row.append(Gtk.Image.new_from_icon_name(icon_name))
            lbl = _label(text, xalign=0.0)
            lbl.set_hexpand(True)
            row.append(lbl)
            btn.set_child(row)
            btn.connect("clicked", lambda *_a: self._menu_action(pop, handler))
            box.append(btn)

        add_item(tr("Presets populares…"), self._open_presets, "view-grid-symbolic")
        add_item(tr("Manual y tutoriales…"), self._open_tutorial_dialog, "help-contents-symbolic")
        add_item(tr("Buscar actualizaciones"), lambda: self._start_update_check(manual=True), "software-update-available-symbolic")
        box.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))
        gh_row_btn = Gtk.Button()
        gh_row_btn.add_css_class("flat")
        gh_row = _box(horizontal=True, spacing=8)
        gh_row.append(_github_icon_widget(16))
        gh_lbl = _label(tr("GitHub (repositorio)"), xalign=0.0)
        gh_lbl.set_hexpand(True)
        gh_row.append(gh_lbl)
        gh_row_btn.set_child(gh_row)
        gh_row_btn.connect("clicked", lambda *_a: self._menu_action(pop, lambda: webbrowser.open(REPO_URL)))
        box.append(gh_row_btn)
        add_item(tr("MiraBox Space (web)"), lambda: webbrowser.open(TEENA_URL), "web-browser-symbolic")
        add_item(tr("Guía de inicio (web)"), lambda: webbrowser.open(GUIDE_URL), "help-contents-symbolic")
        box.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))
        add_item(tr("Salir"), self._quit_app, "application-exit-symbolic")
        pop.set_child(box)
        return pop

    def _build_footer_bar(self):
        bar = _box(horizontal=True, spacing=12)
        bar.add_css_class("footer-bar")

        self.status_label = _label(tr("Listo"), cls="footer-text", xalign=0.0)
        self.status_label.set_hexpand(True)
        self.status_label.set_ellipsize(3)
        self.status_label.set_valign(Gtk.Align.CENTER)
        bar.append(self.status_label)

        right = _label(tr("{n} teclas · v{v}", n=KEYS, v=core.get_app_version()), cls="footer-text")
        right.set_valign(Gtk.Align.CENTER)
        bar.append(right)
        return bar

    def _build_body(self):
        body = _box(horizontal=True, spacing=0)
        body.set_vexpand(True)
        body.set_hexpand(True)

        self.left_panel = self._build_scenes_panel()
        self.left_panel.set_size_request(248, -1)
        self.left_panel.set_hexpand(False)
        self.left_panel.set_vexpand(True)

        self.center_panel = self._build_center()
        self.center_panel.set_hexpand(True)
        self.center_panel.set_vexpand(True)

        self.right_panel = self._build_library_panel()
        self.right_panel.set_size_request(286, -1)
        self.right_panel.set_hexpand(False)
        self.right_panel.set_vexpand(True)

        body.append(self.left_panel)
        body.append(self.center_panel)
        body.append(self.right_panel)
        return body

    # ------------------------------------------------------------------
    # left sidebar — scenes
    # ------------------------------------------------------------------
    def _build_scenes_panel(self):
        panel = _box(spacing=10)
        panel.add_css_class("app-sidebar")
        panel.add_css_class("left")
        panel.set_margin_top(0)
        panel.set_margin_bottom(0)

        # Header with title, count badge, add button and clean overflow menu
        head = _box(horizontal=True, spacing=6)
        head.set_margin_top(12)
        head.set_margin_start(14)
        head.set_margin_end(10)
        head.append(_label(tr("Escenas"), cls="heading", xalign=0.0))
        self.scene_count = _label("0", cls="count-badge")
        self.scene_count.set_valign(Gtk.Align.CENTER)
        head.append(self.scene_count)
        sp = _box(horizontal=True)
        sp.set_hexpand(True)
        head.append(sp)
        head.append(_icon_button("list-add-symbolic", tr("Nueva escena"), self._add_scene))
        head.append(self._build_scene_menu())
        panel.append(head)

        self.scene_list = Gtk.ListBox()
        self.scene_list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.scene_list.add_css_class("navigation-sidebar")
        self.scene_list.set_vexpand(True)
        self.scene_list.connect("selected-rows-changed", self._on_scene_rows_changed)
        scene_scroll = Gtk.ScrolledWindow()
        scene_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scene_scroll.set_vexpand(True)
        scene_scroll.set_hexpand(True)
        scene_scroll.set_child(self.scene_list)
        panel.append(scene_scroll)

        # Footer controls: presets button + collapsible auto-switch
        foot = _box(spacing=10)
        foot.set_margin_start(12)
        foot.set_margin_end(12)
        foot.set_margin_bottom(12)

        presets_btn = Gtk.Button()
        presets_content = Adw.ButtonContent(label=tr("Presets populares…"), icon_name="view-grid-symbolic")
        presets_btn.set_child(presets_content)
        presets_btn.connect("clicked", lambda *_a: self._open_presets())
        foot.append(presets_btn)

        link_box = Gtk.ListBox()
        link_box.set_selection_mode(Gtk.SelectionMode.NONE)
        link_box.add_css_class("boxed-list")

        self.link_expander = Adw.ExpanderRow()
        self.link_expander.set_title(tr("Cambio automático"))
        self.link_expander.set_subtitle(tr("Sin vincular"))

        link_row = Adw.ActionRow()
        link_row.set_title(tr("Proceso"))
        self.link_entry = Gtk.Entry()
        self.link_entry.set_placeholder_text(tr("ej. obs, firefox"))
        self.link_entry.set_valign(Gtk.Align.CENTER)
        self.link_entry.set_hexpand(True)
        self.link_entry.connect("activate", lambda *_a: self._save_scene_link())
        link_row.add_suffix(self.link_entry)
        self.link_expander.add_row(link_row)

        save_row = Adw.ActionRow()
        save_link_btn = Gtk.Button(label=tr("Guardar vínculo"))
        save_link_btn.add_css_class("suggested-action")
        save_link_btn.set_valign(Gtk.Align.CENTER)
        save_link_btn.set_hexpand(True)
        save_link_btn.connect("clicked", lambda *_a: self._save_scene_link())
        save_row.set_child(save_link_btn)
        save_row.set_margin_top(4)
        save_row.set_margin_bottom(4)
        save_row.set_margin_start(8)
        save_row.set_margin_end(8)
        self.link_expander.add_row(save_row)

        link_box.append(self.link_expander)
        foot.append(link_box)
        panel.append(foot)
        return panel

    def _build_scene_menu(self):
        popover = Gtk.Popover()
        popover.set_has_arrow(True)
        content = _box(spacing=2)
        content.set_margin_top(6)
        content.set_margin_bottom(6)
        content.set_margin_start(6)
        content.set_margin_end(6)

        def add_item(text, handler, icon_name, destructive=False):
            button = Gtk.Button()
            button.add_css_class("flat")
            if destructive:
                button.add_css_class("destructive-action")
            row = _box(horizontal=True, spacing=8)
            row.append(Gtk.Image.new_from_icon_name(icon_name))
            lbl = _label(text, xalign=0.0)
            lbl.set_hexpand(True)
            row.append(lbl)
            button.set_child(row)
            button.connect("clicked", lambda *_a, h=handler, p=popover: self._menu_action(p, h))
            content.append(button)

        add_item(tr("Renombrar escena"), self._rename_scene, "document-edit-symbolic")
        add_item(tr("Duplicar escena"), self._duplicate_scene, "edit-copy-symbolic")
        content.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))
        add_item(tr("Importar escena…"), self._import_scene, "document-open-symbolic")
        add_item(tr("Exportar escena…"), self._export_scene, "document-save-as-symbolic")
        content.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))
        add_item(tr("Eliminar escena"), self._delete_scene, "user-trash-symbolic", destructive=True)

        popover.set_child(content)
        menu_btn = Gtk.MenuButton(popover=popover)
        menu_btn.set_icon_name("view-more-symbolic")
        menu_btn.set_has_frame(False)
        menu_btn.set_tooltip_text(tr("Opciones de escena"))
        return menu_btn

    def _menu_action(self, popover, handler):
        try:
            popover.popdown()
        except Exception:
            pass
        handler()

    # ------------------------------------------------------------------
    # center — scene header + unified pagination + 5x3 hardware deck + inspector
    # ------------------------------------------------------------------
    def _build_center(self):
        panel = _box(spacing=14)
        panel.set_margin_top(14)
        panel.set_margin_bottom(14)
        panel.set_margin_start(18)
        panel.set_margin_end(18)
        panel.set_hexpand(True)
        panel.set_vexpand(True)

        # Unified scene + pagination header row
        header = _box(horizontal=True, spacing=10)
        self.scene_heading = _label("Default", cls="title-3", xalign=0.0)
        self.scene_heading.set_ellipsize(3)
        header.append(self.scene_heading)

        self.page_chip = _label(tr("Página {n}", n=1), cls="page-chip")
        self.page_chip.set_valign(Gtk.Align.CENTER)
        header.append(self.page_chip)

        spacer = _box(horizontal=True)
        spacer.set_hexpand(True)
        header.append(spacer)

        # Grouped pagination controls (.linked)
        pager = _box(horizontal=True, spacing=0)
        pager.add_css_class("linked")
        self.prev_page = _icon_button("go-previous-symbolic", tr("Página anterior"), lambda: self._change_page(-1), [])
        pager.append(self.prev_page)
        self.page_pills = _box(horizontal=True, spacing=0)
        pager.append(self.page_pills)
        self.next_page = _icon_button("go-next-symbolic", tr("Página siguiente"), lambda: self._change_page(1), [])
        pager.append(self.next_page)
        pager.append(_icon_button("list-add-symbolic", tr("Añadir página"), self._add_page, []))
        header.append(pager)

        header.append(_icon_button("document-edit-symbolic", tr("Renombrar página"), self._rename_page))
        self.delete_page_btn = _icon_button(
            "user-trash-symbolic",
            tr("Eliminar página"),
            self._delete_page,
            ["flat", "destructive-action"],
        )
        header.append(self.delete_page_btn)
        panel.append(header)

        # Centered hardware deck canvas
        deck_wrap = _box()
        deck_wrap.set_vexpand(True)
        deck_wrap.set_hexpand(True)
        deck_wrap.set_valign(Gtk.Align.CENTER)
        deck_wrap.set_halign(Gtk.Align.CENTER)

        deck_bezel = _box(horizontal=True, spacing=8)
        deck_bezel.add_css_class("deck-bezel")
        self.deck = deck_bezel

        self.tile_grid = Gtk.Grid()
        self.tile_grid.set_column_spacing(10)
        self.tile_grid.set_row_spacing(10)
        deck_bezel.append(self.tile_grid)
        self._build_tiles()

        # Subtle hardware divider + 3 display-only vertical side-screen widgets (slots 16-18)
        sep = Gtk.Separator(orientation=Gtk.Orientation.VERTICAL)
        sep.add_css_class("side-divider")
        deck_bezel.append(sep)
        self.side_sep = sep

        side_col = _box(spacing=10)
        side_col.add_css_class("side-strip")
        side_col.set_valign(Gtk.Align.CENTER)
        self._build_side_widgets(side_col)
        deck_bezel.append(side_col)
        self.side_col = side_col

        # Fallback drop target on bezel -> assigns library action to currently selected key
        bezel_drop = Gtk.DropTarget.new(str, Gdk.DragAction.COPY)
        bezel_drop.connect("enter", lambda *_a: Gdk.DragAction.COPY if self._drag_function is not None else Gdk.DragAction(0))
        bezel_drop.connect("motion", lambda *_a: Gdk.DragAction.COPY if self._drag_function is not None else Gdk.DragAction(0))
        bezel_drop.connect("drop", lambda *_a: self._drop_on_key(self.selected_key))
        deck_bezel.add_controller(bezel_drop)

        # Align a subtle "WIDGETS" label directly above the side strip without pushing row alignment
        bezel_ov = Gtk.Overlay()
        bezel_ov.set_child(deck_bezel)
        side_kicker = _label(tr("WIDGETS"), cls="side-kicker", xalign=0.5)
        side_kicker.set_tooltip_text(tr("Haz clic para configurar · arrastra para mover"))
        side_kicker.set_halign(Gtk.Align.END)
        side_kicker.set_valign(Gtk.Align.START)
        side_kicker.set_margin_end(28)
        side_kicker.set_margin_top(2)
        side_kicker.set_can_target(False)
        bezel_ov.add_overlay(side_kicker)
        self.side_kicker = side_kicker
        deck_wrap.append(bezel_ov)
        panel.append(deck_wrap)

        # Key Inspector (.card + native .boxed-list)
        panel.append(self._build_inspector())
        return panel

    def _build_tiles(self):
        for i in range(1, KEYS + 1):
            tile = Gtk.Button()
            tile.add_css_class("tile-btn")
            tile.set_size_request(88, 88)
            tile.set_halign(Gtk.Align.CENTER)
            tile.set_tooltip_text(f"Tecla {i}")
            tile.connect("clicked", lambda *_a, n=i: self._select_key(n))

            image = Gtk.Image()
            image.set_pixel_size(84)
            tile.set_child(image)
            self.tile_images[i] = image

            # Direct drag-and-drop onto any individual physical key (from library OR another key)
            drop = Gtk.DropTarget.new(str, Gdk.DragAction.COPY | Gdk.DragAction.MOVE)
            drop.connect("enter", lambda *_a, n=i, btn=tile: self._handle_tile_drag_enter(n, btn))
            drop.connect("motion", lambda *_a, n=i, btn=tile: self._handle_tile_drag_enter(n, btn))
            drop.connect("leave", lambda *_a, btn=tile: btn.remove_css_class("drop-hover"))
            drop.connect("drop", lambda _dt, val, _x, _y, n=i, btn=tile: self._handle_tile_drop(n, btn, val))
            tile.add_controller(drop)

            # Drag source in CAPTURE phase so Gtk.Button's internal GestureClick
            # never swallows drags before GTK4 starts the move sequence.
            drag = Gtk.DragSource(actions=Gdk.DragAction.MOVE)
            drag.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
            drag.connect("prepare", lambda src, _x, _y, n=i: self._on_tile_drag_prepare(src, n))
            drag.connect("drag-begin", lambda src, _gdrag, n=i, btn=tile: self._on_tile_drag_begin(src, n, btn))
            drag.connect("drag-end", lambda *_a, btn=tile: self._on_tile_drag_end(btn))
            drag.connect("drag-cancel", lambda *_a, btn=tile: self._on_tile_drag_end(btn) or False)
            tile.add_controller(drag)

            self.tile_grid.attach(self._wrap_tile_overlay(i, tile), (i - 1) % 5, (i - 1) // 5, 1, 1)
            self.tiles[i] = tile

    def _wrap_tile_overlay(self, key_num, tile_btn):
        ov = Gtk.Overlay()
        ov.set_child(tile_btn)
        dot = Gtk.Box()
        dot.add_css_class("widget-alert-dot")
        dot.set_halign(Gtk.Align.END)
        dot.set_valign(Gtk.Align.START)
        dot.set_can_target(False)
        dot.set_visible(False)
        ov.add_overlay(dot)
        self.tile_alert_dots[key_num] = dot
        return ov

    def _build_side_widgets(self, container):
        for slot in range(1, core.SIDE_SLOTS + 1):
            ov = Gtk.Overlay()
            ov.add_css_class("side-tile-overlay")
            ov.set_halign(Gtk.Align.CENTER)

            btn = Gtk.Button()
            btn.add_css_class("side-tile-btn")
            btn.set_size_request(78, 78)
            btn.set_halign(Gtk.Align.CENTER)
            btn.set_cursor_from_name("pointer")
            btn.set_tooltip_text(tr("Barra lateral · Slot {n}", n=slot))
            btn.connect("clicked", lambda *_a, s=slot: self._open_side_widget_dialog(s))

            img = Gtk.Image()
            img.set_pixel_size(76)
            btn.set_child(img)

            empty_box = _box(spacing=2)
            empty_box.set_halign(Gtk.Align.CENTER)
            empty_box.set_valign(Gtk.Align.CENTER)
            plus = Gtk.Image.new_from_icon_name("list-add-symbolic")
            plus.set_pixel_size(20)
            plus.add_css_class("dim-label")
            empty_box.append(plus)
            elbl = _label(tr("Widget"), cls="side-empty-label", xalign=0.5)
            empty_box.append(elbl)

            # Drop onto side slot (accepts library widget, another side slot, or key widget)
            drop = Gtk.DropTarget.new(str, Gdk.DragAction.COPY | Gdk.DragAction.MOVE)
            drop.connect("enter", lambda *_a, s=slot, b=btn: self._handle_side_drag_enter(s, b))
            drop.connect("motion", lambda *_a, s=slot, b=btn: self._handle_side_drag_enter(s, b))
            drop.connect("leave", lambda *_a, b=btn: b.remove_css_class("drop-hover"))
            drop.connect("drop", lambda _dt, val, _x, _y, s=slot, b=btn: self._handle_side_drop(s, b, val))
            btn.add_controller(drop)

            # Drag source in CAPTURE phase to move/swap side widgets freely
            drag = Gtk.DragSource(actions=Gdk.DragAction.MOVE)
            drag.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
            drag.connect("prepare", lambda src, _x, _y, s=slot: self._on_side_drag_prepare(src, s))
            drag.connect("drag-begin", lambda src, _gdrag, s=slot, b=btn: self._on_side_drag_begin(src, s, b))
            drag.connect("drag-end", lambda *_a, b=btn: self._on_side_drag_end(b))
            drag.connect("drag-cancel", lambda *_a, b=btn: self._on_side_drag_end(b) or False)
            btn.add_controller(drag)

            ov.set_child(btn)

            dot = Gtk.Box()
            dot.add_css_class("widget-alert-dot")
            dot.set_halign(Gtk.Align.END)
            dot.set_valign(Gtk.Align.START)
            dot.set_can_target(False)
            dot.set_visible(False)
            ov.add_overlay(dot)

            badge = Gtk.Image.new_from_icon_name("document-edit-symbolic")
            badge.set_pixel_size(12)
            badge.add_css_class("side-edit-badge")
            badge.set_halign(Gtk.Align.END)
            badge.set_valign(Gtk.Align.END)
            badge.set_can_target(False)
            ov.add_overlay(badge)

            container.append(ov)
            self.side_tiles[slot] = btn
            self.side_images[slot] = img
            self.side_empty_boxes[slot] = empty_box
            self.side_alert_dots[slot] = dot

    def _get_side_widgets_cfg(self):
        cfg = core.normalize_side_widgets(self.data["settings"].get("side_widgets"))
        self.data["settings"]["side_widgets"] = cfg
        return cfg

    def _request_side_poll(self, force_weather=False):
        if force_weather:
            with self._side_poll_lock:
                self._side_poll_force_weather = True
        self._side_poll_event.set()

    def _has_side_bar(self):
        return int(self._active_device_profile.get("side_slots", core.SIDE_SLOTS) or 0) > 0

    def _apply_device_profile(self, profile):
        prof = dict(profile or core.DEFAULT_DEVICE_PROFILE)
        self._active_device_profile = prof
        has_side = int(prof.get("side_slots", 0) or 0) > 0
        for w in (getattr(self, "side_sep", None), getattr(self, "side_col", None), getattr(self, "side_kicker", None)):
            if w is not None:
                w.set_visible(has_side)
        if getattr(self, "_window_title", None) is not None and self.device is not None:
            exp = f" · {tr('Experimental')}" if not prof.get("tested", True) else ""
            self._window_title.set_subtitle(f"{prof['name']} ({prof['vid']:04X}:{prof['pid']:04X}){exp}")

    def _collect_all_widget_cfgs(self):
        """Return combined dict of side slots (if present) + active-page key widgets for polling."""
        combined = {}
        if self._has_side_bar():
            side_map = core.normalize_side_widgets(self.data.get("settings", {}).get("side_widgets"))
            for s in range(1, core.SIDE_SLOTS + 1):
                combined[f"side:{s}"] = side_map[str(s)]
        try:
            if self.data.get("scenes"):
                keys_map = self.page.get("keys") or {}
                for k in range(1, KEYS + 1):
                    item = keys_map.get(str(k)) or {}
                    if item.get("kind") == "widget":
                        combined[f"key:{k}"] = core.normalize_widget_cfg(item.get("widget"), fallback_type="clock")
        except Exception:
            pass
        return combined

    def _side_poll_loop(self):
        while self._running:
            with self._side_poll_lock:
                force_weather = self._side_poll_force_weather
                self._side_poll_force_weather = False
            try:
                cfg_map = self._collect_all_widget_cfgs()
                self._widget_collector.collect_for_config(cfg_map, core.read_system_metrics, force_weather=force_weather)
            except Exception as exc:
                logging.debug("Widget poll error: %s", exc)
            self._side_poll_event.wait(3.0)
            self._side_poll_event.clear()
        self._side_poll_started = False

    def _get_side_snapshot(self):
        snap = self._widget_collector.get_snapshot()
        if not snap.get("metrics"):
            snap["metrics"] = core.read_system_metrics()
        return snap

    def _dispatch_widget_alert(self, slot_label, nid, wcfg, alert_eval):
        summary = alert_eval.get("summary") or tr("Alerta · MiraBox Control")
        if wcfg.get("alert_notify") and getattr(self, "app", None) is not None:
            try:
                note = Gio.Notification.new(tr("Alerta · MiraBox Control"))
                note.set_body(f"{slot_label}: {summary}")
                self.app.send_notification(nid, note)
            except Exception as exc:
                logging.debug("Alert notification failed: %s", exc)
        if wcfg.get("alert_wake") and self._asleep:
            try:
                self.wake_device()
            except Exception as exc:
                logging.debug("Alert wake_device failed: %s", exc)
        cmd = str(wcfg.get("alert_command") or "").strip()
        if cmd:
            try:
                subprocess.Popen(cmd, shell=True, start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except Exception as exc:
                logging.warning("Alert command failed for %s: %s", slot_label, exc)

    def _update_alert_dot(self, dot, wcfg, alert_eval):
        if dot is None:
            return
        enabled = bool(wcfg.get("alert_enabled")) and bool((widgets.WIDGET_ALERT_DEFAULTS.get(wcfg.get("type")) or {}).get("supported"))
        if not enabled:
            dot.set_visible(False)
            dot.remove_css_class("alerting")
            return
        dot.set_visible(True)
        if alert_eval.get("is_alert"):
            dot.add_css_class("alerting")
        else:
            dot.remove_css_class("alerting")

    def _tick_side_widgets(self):
        if not self._running:
            self._side_timer_id = None
            return False
        self._blink_phase = not self._blink_phase
        self._refresh_side_widgets(force=False, upload=not self._asleep)
        return True

    def _refresh_side_widgets(self, force=False, upload=False):
        if not self.side_images and not self.tile_images:
            return
        cfg_map = self._get_side_widgets_cfg()
        snap = self._get_side_snapshot()
        scene_name = self.data.get("selected_scene", "")
        page_num = (self.scene.get("page", 0) if self.data.get("scenes") else 0) + 1
        changed_side = []
        changed_keys = []
        ui_visible = force or (self.win is not None and self.win.get_visible())

        # ---- 1) Vertical side slots (hardware keys 16-18, only on models with side LCDs) ----
        has_side = self._has_side_bar()
        for slot in (range(1, core.SIDE_SLOTS + 1) if has_side else ()):
            if slot not in self.side_images:
                continue
            wcfg = cfg_map[str(slot)]
            slot_key = f"side:{slot}"
            alert_eval = widgets.evaluate_widget_alert(wcfg, snap, slot_key=slot_key)
            edge = self._alert_tracker.update(slot_key, alert_eval["is_alert"])
            if edge == "triggered":
                self._dispatch_widget_alert(tr("Barra lateral · Slot {n}", n=slot), f"side-alert-{slot}", wcfg, alert_eval)
            self._update_alert_dot(self.side_alert_dots.get(slot), wcfg, alert_eval)
            if self._asleep and not force:
                continue

            btn = self.side_tiles.get(slot)
            is_empty = wcfg.get("type") == "none"
            if btn is not None:
                if is_empty:
                    btn.add_css_class("is-empty")
                    if btn.get_child() is not self.side_empty_boxes.get(slot):
                        btn.set_child(self.side_empty_boxes[slot])
                else:
                    btn.remove_css_class("is-empty")
                    if btn.get_child() is not self.side_images.get(slot):
                        btn.set_child(self.side_images[slot])

            sig = widgets.side_widget_signature(
                wcfg, snap, scene_name=scene_name, page_num=page_num,
                blink_phase=self._blink_phase, alert_eval=alert_eval, slot_key=slot_key,
            )
            if not force and self._side_sigs.get(slot) == sig:
                continue
            self._side_sigs[slot] = sig
            try:
                path = core.render_side_widget(
                    slot, wcfg, snapshot=snap, scene_name=scene_name,
                    page_num=page_num, blink_phase=self._blink_phase, alert_eval=alert_eval,
                )
                if ui_visible and not is_empty:
                    self.side_images[slot].set_from_file(str(path))
                if btn is not None:
                    if is_empty:
                        btn.set_tooltip_text(tr("Vacío · clic para añadir widget o arrastra uno aquí"))
                    else:
                        type_label = dict(core.SIDE_WIDGET_TYPES).get(wcfg["type"], wcfg["type"])
                        tip = f"{tr('Barra lateral · Slot {n}', n=slot)} · {tr(type_label)} — {tr('Haz clic para configurar · arrastra para mover')}"
                        if alert_eval.get("is_alert") and alert_eval.get("summary"):
                            tip = f"{tip} · {alert_eval['summary']}"
                        btn.set_tooltip_text(tip)
                if upload and self.device is not None and not self._asleep:
                    changed_side.append((slot, path))
            except Exception as exc:
                logging.warning("Side widget %s render error: %s", slot, exc)

        # ---- 2) Active-page main-key widgets (hardware keys 1-15) ----
        if self.data.get("scenes"):
            keys_map = self.page.get("keys") or {}
            for k in range(1, KEYS + 1):
                item = keys_map.get(str(k)) or {}
                dot = self.tile_alert_dots.get(k)
                if item.get("kind") != "widget":
                    self._key_widget_sigs.pop(k, None)
                    self._alert_tracker.reset(f"key:{k}")
                    if dot is not None:
                        dot.set_visible(False)
                        dot.remove_css_class("alerting")
                    continue
                wcfg = core.normalize_widget_cfg(item.get("widget"), fallback_type="clock")
                slot_key = f"key:{k}"
                alert_eval = widgets.evaluate_widget_alert(wcfg, snap, slot_key=slot_key)
                edge = self._alert_tracker.update(slot_key, alert_eval["is_alert"])
                if edge == "triggered":
                    self._dispatch_widget_alert(tr("Tecla {n}", n=k), f"key-alert-{k}", wcfg, alert_eval)
                self._update_alert_dot(dot, wcfg, alert_eval)
                if self._asleep and not force:
                    continue
                sig = widgets.side_widget_signature(
                    wcfg, snap, scene_name=scene_name, page_num=page_num,
                    blink_phase=self._blink_phase, alert_eval=alert_eval, slot_key=slot_key,
                )
                if not force and self._key_widget_sigs.get(k) == sig:
                    continue
                self._key_widget_sigs[k] = sig
                try:
                    path = core.render_key(
                        k, item, self.data["settings"], snapshot=snap,
                        scene_name=scene_name, page_num=page_num,
                        blink_phase=self._blink_phase, alert_eval=alert_eval,
                    )
                    if ui_visible and k in self.tile_images:
                        self.tile_images[k].set_from_file(str(path))
                    if k in self.tiles:
                        type_label = dict(core.SIDE_WIDGET_TYPES).get(wcfg["type"], wcfg["type"])
                        tip = f"{tr('Tecla {n}', n=k)} · {tr(type_label)}"
                        if alert_eval.get("is_alert") and alert_eval.get("summary"):
                            tip = f"{tip} · {alert_eval['summary']}"
                        self.tiles[k].set_tooltip_text(tip)
                    if upload and self.device is not None and not self._asleep:
                        changed_keys.append((k, path))
                except Exception as exc:
                    logging.warning("Key widget %s render error: %s", k, exc)

        if changed_keys or changed_side:
            self._queue_widget_uploads(changed_keys, changed_side)

    def _queue_side_uploads(self, items):
        self._queue_widget_uploads((), items)

    def _queue_widget_uploads(self, key_items=(), side_items=()):
        with self._side_upload_lock:
            for k, p in (key_items or ()):
                self._pending_key_uploads[k] = p
            for s, p in (side_items or ()):
                self._pending_side_uploads[s] = p
            if self._side_upload_active:
                return
            self._side_upload_active = True

        def drain():
            while True:
                with self._side_upload_lock:
                    if (not self._pending_key_uploads and not self._pending_side_uploads) or not self._running or self._asleep:
                        self._pending_key_uploads.clear()
                        self._pending_side_uploads.clear()
                        self._side_upload_active = False
                        return
                    k_batch = list(self._pending_key_uploads.items())
                    s_batch = list(self._pending_side_uploads.items())
                    self._pending_key_uploads.clear()
                    self._pending_side_uploads.clear()
                dev = self.device
                if dev is not None:
                    core.upload_mixed_widgets(dev, k_batch, s_batch)

        threading.Thread(target=drain, daemon=True).start()

    def _open_side_widget_dialog(self, slot):
        return self._open_widget_dialog("side", slot)

    def _widget_summary_text(self, wcfg):
        cfg = core.normalize_widget_cfg(wcfg, fallback_type="clock")
        base = tr(dict(core.SIDE_WIDGET_TYPES).get(cfg["type"], cfg["type"]))
        parts = [base]
        if cfg["type"] == "weather" and cfg.get("city"):
            parts.append(cfg["city"])
        elif cfg["type"] == "custom_cmd" and cfg.get("cmd"):
            parts.append(cfg["cmd"][:18])
        if cfg.get("alert_enabled"):
            parts.append(f"⚠ {cfg.get('alert_threshold', '')}" if (widgets.WIDGET_ALERT_DEFAULTS.get(cfg["type"]) or {}).get("direction") in ("high", "low") else "⚠")
        return " · ".join(parts)

    def _open_widget_dialog(self, target_kind, target_id):
        slot = int(target_id)
        is_key = (target_kind == "key")
        tracker_key = f"key:{slot}" if is_key else f"side:{slot}"
        if is_key:
            item = self.keys[str(slot)]
            cur = core.normalize_widget_cfg(item.get("widget"), fallback_type="clock")
            dlg_title = f"{tr('Tecla {n}', n=slot)} · {tr('Widget')}"
            dlg_sub = tr("Widget en vivo")
        else:
            cfg_map = self._get_side_widgets_cfg()
            cur = dict(cfg_map[str(slot)])
            dlg_title = tr("Barra lateral · Slot {n}", n=slot)
            dlg_sub = tr("Pantalla secundaria (solo visual)")

        dialog = Adw.Dialog()
        dialog.set_title(dlg_title)
        dialog.set_content_width(460)
        dialog.set_content_height(640)

        tv = Adw.ToolbarView()
        hb = Adw.HeaderBar()
        hb.set_show_end_title_buttons(True)
        hb.set_title_widget(Adw.WindowTitle(title=dlg_title, subtitle=dlg_sub))
        tv.add_top_bar(hb)

        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        shell = _box(spacing=14)
        shell.set_margin_top(14)
        shell.set_margin_bottom(18)
        shell.set_margin_start(18)
        shell.set_margin_end(18)

        preview_img = Gtk.Image()
        preview_img.set_pixel_size(92)
        preview_box = _box()
        preview_box.set_halign(Gtk.Align.CENTER)
        preview_box.append(preview_img)
        shell.append(preview_box)

        # ---- Main widget configuration group ----
        main_group = Adw.PreferencesGroup(title=tr("Opciones del widget"))

        type_codes = [t for t, _l in core.SIDE_WIDGET_TYPES]
        type_labels = [tr(l) for _t, l in core.SIDE_WIDGET_TYPES]
        type_row = Adw.ComboRow(title=tr("Tipo de widget"))
        type_row.set_model(Gtk.StringList.new(type_labels))
        type_row.set_selected(type_codes.index(cur["type"]) if cur["type"] in type_codes else 0)
        _enable_combo_search(type_row)
        main_group.add(type_row)

        label_row = Adw.EntryRow(title=tr("Etiqueta opcional"))
        label_row.set_text(cur.get("label", ""))
        main_group.add(label_row)

        # Peripheral battery selector
        periph_ids = ["auto"]
        periph_row = Adw.ComboRow(title=tr("Dispositivo"))

        def populate_peripherals(items):
            periph_ids.clear()
            periph_ids.append("auto")
            labels = [tr("Automático (batería más baja)")]
            for d in items:
                periph_ids.append(d["id"])
                lbl = f"{d['name']} ({d['percentage']}%)"
                labels.append(lbl)
            periph_row.set_model(Gtk.StringList.new(labels))
            cur_id = cur.get("device_id") or "auto"
            periph_row.set_selected(periph_ids.index(cur_id) if cur_id in periph_ids else 0)

        cached_periphs = self._get_side_snapshot().get("peripherals") or []
        populate_peripherals(cached_periphs)
        main_group.add(periph_row)

        # Weather city row + manual refresh button
        city_row = Adw.EntryRow(title=tr("Ciudad"))
        city_row.set_text(cur.get("city", ""))
        city_refresh_btn = Gtk.Button.new_from_icon_name("view-refresh-symbolic")
        city_refresh_btn.set_valign(Gtk.Align.CENTER)
        city_refresh_btn.set_tooltip_text(tr("Actualizar ahora"))
        city_refresh_btn.add_css_class("flat")
        city_row.add_suffix(city_refresh_btn)
        main_group.add(city_row)

        # Mic / Audio mode
        mic_codes = [m for m, _l in widgets.MIC_MODES]
        mic_row = Adw.ComboRow(title=tr("Modo"))
        mic_row.set_model(Gtk.StringList.new([tr(l) for _m, l in widgets.MIC_MODES]))
        mic_row.set_selected(mic_codes.index(cur.get("mic_mode", "mic")) if cur.get("mic_mode") in mic_codes else 0)
        main_group.add(mic_row)

        # Network mode
        net_codes = [m for m, _l in widgets.NET_MODES]
        net_row = Adw.ComboRow(title=tr("Modo"))
        net_row.set_model(Gtk.StringList.new([tr(l) for _m, l in widgets.NET_MODES]))
        net_row.set_selected(net_codes.index(cur.get("net_mode", "speed")) if cur.get("net_mode") in net_codes else 0)
        main_group.add(net_row)

        # Custom command & interval
        cmd_row = Adw.EntryRow(title=tr("Comando"))
        cmd_row.set_text(cur.get("cmd", ""))
        main_group.add(cmd_row)

        interval_row = Adw.SpinRow.new_with_range(2, 3600, 1)
        interval_row.set_title(tr("Intervalo (s)"))
        interval_row.set_value(float(cur.get("interval", 10)))
        main_group.add(interval_row)

        # Image picker
        img_row = Adw.ActionRow(
            title=tr("Imagen del widget"),
            subtitle=Path(cur["image"]).name if cur.get("image") and Path(cur["image"]).is_file() else "—",
        )
        img_pick_btn = Gtk.Button(label=tr("Elegir…"))
        img_pick_btn.set_valign(Gtk.Align.CENTER)
        img_row.add_suffix(img_pick_btn)
        main_group.add(img_row)

        # Color swatches
        color_row = Adw.ActionRow(title=tr("Color de acento"))
        swatch_box = _box(horizontal=True, spacing=6)
        swatch_box.set_valign(Gtk.Align.CENTER)
        swatch_btns = []
        color_row.add_suffix(swatch_box)
        main_group.add(color_row)

        shell.append(main_group)

        # ---- Alerts & triggers group ----
        alert_group = Adw.PreferencesGroup(title=tr("Alertas y desencadenantes"))

        alert_enable_row = Adw.SwitchRow(title=tr("Activar alerta"))
        alert_enable_row.set_active(bool(cur.get("alert_enabled", False)))
        alert_group.add(alert_enable_row)

        mode_codes = [m for m, _l in widgets.WIDGET_ALERT_MODES]
        alert_mode_row = Adw.ComboRow(title=tr("Efecto visual"))
        alert_mode_row.set_model(Gtk.StringList.new([tr(l) for _m, l in widgets.WIDGET_ALERT_MODES]))
        alert_mode_row.set_selected(mode_codes.index(cur.get("alert_mode", "both")) if cur.get("alert_mode") in mode_codes else 2)
        alert_group.add(alert_mode_row)

        threshold_adj = Gtk.Adjustment(value=80, lower=0, upper=100, step_increment=1, page_increment=5)
        threshold_row = Adw.SpinRow(title=tr("Umbral máximo"), adjustment=threshold_adj)
        alert_group.add(threshold_row)

        alert_notify_row = Adw.SwitchRow(title=tr("Notificación en escritorio"))
        alert_notify_row.set_active(bool(cur.get("alert_notify", False)))
        alert_group.add(alert_notify_row)

        alert_wake_row = Adw.SwitchRow(title=tr("Despertar MiraBox si está en reposo"))
        alert_wake_row.set_active(bool(cur.get("alert_wake", False)))
        alert_group.add(alert_wake_row)

        alert_cmd_row = Adw.EntryRow(title=tr("Comando al dispararse (opcional)"))
        alert_cmd_row.set_text(cur.get("alert_command", ""))
        alert_group.add(alert_cmd_row)

        shell.append(alert_group)

        syncing = {"flag": False}

        def refresh_preview():
            snap = self._get_side_snapshot()
            sname = self.data.get("selected_scene", "")
            pnum = self.scene.get("page", 0) + 1
            ev = widgets.evaluate_widget_alert(cur, snap, slot_key=tracker_key)
            if is_key:
                fake_item = {"kind": "widget", "widget": dict(cur)}
                p = core.render_key(slot, fake_item, self.data["settings"], snapshot=snap, scene_name=sname, page_num=pnum, alert_eval=ev)
            else:
                p = core.render_side_widget(slot, cur, snapshot=snap, scene_name=sname, page_num=pnum, alert_eval=ev)
            preview_img.set_from_file(str(p))

        def update_row_visibility():
            wtype = cur["type"]
            periph_row.set_visible(wtype == "peripheral_battery")
            city_row.set_visible(wtype == "weather")
            mic_row.set_visible(wtype == "mic_audio")
            net_row.set_visible(wtype == "network")
            cmd_row.set_visible(wtype == "custom_cmd")
            interval_row.set_visible(wtype == "custom_cmd")
            img_row.set_visible(wtype == "image")

            meta = widgets.WIDGET_ALERT_DEFAULTS.get(wtype) or {}
            supported = bool(meta.get("supported")) and not (wtype == "network" and cur.get("net_mode") != "vpn")
            alert_group.set_visible(supported)
            enabled = bool(cur.get("alert_enabled", False))
            alert_mode_row.set_sensitive(enabled)
            alert_notify_row.set_sensitive(enabled)
            alert_wake_row.set_sensitive(enabled)
            alert_cmd_row.set_sensitive(enabled)

            direction = meta.get("direction", "none")
            show_thresh = supported and direction in ("high", "low")
            threshold_row.set_visible(show_thresh)
            threshold_row.set_sensitive(enabled)
            if show_thresh:
                syncing["flag"] = True
                unit = meta.get("unit", "")
                base_t = tr("Umbral mínimo") if direction == "low" else tr("Umbral máximo")
                threshold_row.set_title(f"{base_t} ({unit})" if unit else base_t)
                threshold_adj.set_lower(float(meta.get("min", 0)))
                threshold_adj.set_upper(float(meta.get("max", 100)))
                val = max(float(meta.get("min", 0)), min(float(meta.get("max", 100)), float(cur.get("alert_threshold", meta.get("default", 80)))))
                threshold_adj.set_value(val)
                syncing["flag"] = False

        def commit(force_weather=False):
            norm = core.normalize_widget_cfg(cur, fallback_type=cur.get("type", "clock"))
            if is_key:
                item = self.keys[str(slot)]
                item["kind"] = "widget"
                item["widget"] = norm
                if not item.get("label"):
                    item["label"] = dict(core.SIDE_WIDGET_TYPES).get(norm["type"], "Widget")[:30]
                self._key_widget_sigs.pop(slot, None)
            else:
                self.data["settings"]["side_widgets"][str(slot)] = norm
                self._side_sigs.pop(slot, None)
            core.save_profile(self.data)
            self._request_side_poll(force_weather=force_weather)
            self._refresh_side_widgets(force=True, upload=True)
            if is_key and self.selected_key == slot:
                self._refresh_properties()
            refresh_preview()

        for hex_col in core.SIDE_WIDGET_COLORS:
            sb = Gtk.Button()
            sb.add_css_class("swatch-btn")
            prov = Gtk.CssProvider()
            prov.load_from_string(f"button.swatch-btn {{ background: {hex_col}; }}")
            sb.get_style_context().add_provider(prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
            if hex_col.lower() == cur.get("color", "").lower():
                sb.add_css_class("active")

            def on_swatch(_b, c=hex_col):
                cur["color"] = c
                for other, oc in swatch_btns:
                    if oc.lower() == c.lower():
                        other.add_css_class("active")
                    else:
                        other.remove_css_class("active")
                commit()

            sb.connect("clicked", on_swatch)
            swatch_box.append(sb)
            swatch_btns.append((sb, hex_col))

        def on_type_changed(row, _p):
            idx = row.get_selected()
            if 0 <= idx < len(type_codes):
                new_t = type_codes[idx]
                if new_t != cur["type"]:
                    cur["type"] = new_t
                    cur["alert_threshold"] = widgets.default_alert_threshold(new_t)
                    self._alert_tracker.reset(tracker_key)
                update_row_visibility()
                if new_t == "peripheral_battery":
                    def load_periphs():
                        items = widgets.list_upower_peripherals()
                        GLib.idle_add(lambda: (populate_peripherals(items), refresh_preview()) and False)
                    threading.Thread(target=load_periphs, daemon=True).start()
                commit()

        def on_label_changed(_entry):
            cur["label"] = label_row.get_text().strip()[:14]
            commit()

        def on_periph_changed(row, _p):
            idx = row.get_selected()
            if 0 <= idx < len(periph_ids):
                cur["device_id"] = periph_ids[idx]
                commit()

        debounce_ids = {"city": None, "cmd": None}

        def cancel_debounce(key):
            tid = debounce_ids.get(key)
            if tid is not None:
                try:
                    GLib.source_remove(tid)
                except Exception:
                    pass
                debounce_ids[key] = None

        def on_city_changed(_entry):
            new_city = city_row.get_text().strip()[:60]
            if new_city == cur.get("city", ""):
                return
            cur["city"] = new_city
            cur["lat"] = None
            cur["lon"] = None
            cancel_debounce("city")
            def flush_city():
                debounce_ids["city"] = None
                commit(force_weather=False)
                return False
            debounce_ids["city"] = GLib.timeout_add(700, flush_city)

        def on_city_refresh(*_a):
            cancel_debounce("city")
            city = city_row.get_text().strip()[:60]
            if not city:
                return
            cur["city"] = city
            cur["lat"] = None
            cur["lon"] = None
            commit(force_weather=True)

            def fetch_async():
                wd = widgets.fetch_weather(city, force=True)
                if wd.get("ok"):
                    cur["lat"] = wd.get("lat")
                    cur["lon"] = wd.get("lon")
                    with self._widget_collector._lock:
                        self._widget_collector._snapshot["weather"][city.lower()] = wd
                    GLib.idle_add(lambda: (commit(force_weather=False)) and False)
            threading.Thread(target=fetch_async, daemon=True).start()

        def on_mic_mode_changed(row, _p):
            idx = row.get_selected()
            if 0 <= idx < len(mic_codes):
                cur["mic_mode"] = mic_codes[idx]
                commit()

        def on_net_mode_changed(row, _p):
            idx = row.get_selected()
            if 0 <= idx < len(net_codes):
                cur["net_mode"] = net_codes[idx]
                update_row_visibility()
                commit()

        def on_cmd_changed(_entry):
            cur["cmd"] = cmd_row.get_text().strip()[:300]
            cancel_debounce("cmd")
            def flush_cmd():
                debounce_ids["cmd"] = None
                commit()
                return False
            debounce_ids["cmd"] = GLib.timeout_add(700, flush_cmd)

        def on_interval_changed(row, _p):
            cur["interval"] = int(row.get_value())
            commit()

        def on_pick_img(*_a):
            def apply_img(path):
                cur["image"] = path
                img_row.set_subtitle(Path(path).name)
                commit()
            self._open_file_dialog(
                tr("Imagen del widget"),
                apply_img,
                filter_name=tr("Imágenes (PNG, JPG, WebP, BMP)"),
                patterns=["*.png", "*.PNG", "*.jpg", "*.JPG", "*.jpeg", "*.JPEG", "*.webp", "*.WEBP", "*.bmp", "*.BMP"],
            )

        def on_alert_enabled(row, _p):
            cur["alert_enabled"] = row.get_active()
            self._alert_tracker.reset(tracker_key)
            update_row_visibility()
            commit()

        def on_alert_mode(row, _p):
            idx = row.get_selected()
            if 0 <= idx < len(mode_codes):
                cur["alert_mode"] = mode_codes[idx]
                commit()

        def on_threshold_changed(row, _p):
            if syncing["flag"]:
                return
            cur["alert_threshold"] = int(round(row.get_value()))
            self._alert_tracker.reset(tracker_key)
            commit()

        def on_alert_notify(row, _p):
            cur["alert_notify"] = row.get_active()
            commit()

        def on_alert_wake(row, _p):
            cur["alert_wake"] = row.get_active()
            commit()

        def on_alert_cmd(_entry):
            cur["alert_command"] = alert_cmd_row.get_text().strip()[:300]
            commit()

        type_row.connect("notify::selected", on_type_changed)
        label_row.connect("changed", on_label_changed)
        periph_row.connect("notify::selected", on_periph_changed)
        city_row.connect("changed", on_city_changed)
        city_refresh_btn.connect("clicked", on_city_refresh)
        mic_row.connect("notify::selected", on_mic_mode_changed)
        net_row.connect("notify::selected", on_net_mode_changed)
        cmd_row.connect("changed", on_cmd_changed)
        interval_row.connect("notify::value", on_interval_changed)
        img_pick_btn.connect("clicked", on_pick_img)
        alert_enable_row.connect("notify::active", on_alert_enabled)
        alert_mode_row.connect("notify::selected", on_alert_mode)
        threshold_row.connect("notify::value", on_threshold_changed)
        alert_notify_row.connect("notify::active", on_alert_notify)
        alert_wake_row.connect("notify::active", on_alert_wake)
        alert_cmd_row.connect("changed", on_alert_cmd)

        # Ensure live peripheral list populates even if slot starts as peripheral_battery
        if cur["type"] == "peripheral_battery":
            def init_periphs():
                items = widgets.list_upower_peripherals()
                GLib.idle_add(lambda: (populate_peripherals(items), refresh_preview()) and False)
            threading.Thread(target=init_periphs, daemon=True).start()

        def on_dialog_closed(*_a):
            cancel_debounce("city")
            cancel_debounce("cmd")

        dialog.connect("closed", on_dialog_closed)
        update_row_visibility()
        scroller.set_child(shell)
        tv.set_content(scroller)
        dialog.set_child(tv)
        refresh_preview()
        dialog.present(self.win)

    def _pulse_widget_class(self, widget, cls, duration_ms=340):
        if widget is None or not _animations_enabled():
            return
        key = id(widget)
        prev = self._pulse_timers.pop(key, None)
        if prev is not None:
            try:
                GLib.source_remove(prev)
            except Exception:
                pass
        widget.remove_css_class(cls)
        # Defer re-adding by one tick so GTK4 reliably restarts the CSS keyframe
        def start():
            widget.add_css_class(cls)
            def stop():
                widget.remove_css_class(cls)
                self._pulse_timers.pop(key, None)
                return False
            self._pulse_timers[key] = GLib.timeout_add(duration_ms, stop)
            return False
        self._pulse_timers[key] = GLib.idle_add(start)

    def _animate_deck(self, mode="fade"):
        grid = getattr(self, "tile_grid", None)
        if grid is None or not _animations_enabled():
            return
        for c in ("deck-slide-next", "deck-slide-prev", "deck-fade-in"):
            grid.remove_css_class(c)
        cls = "deck-slide-next" if mode == "next" else ("deck-slide-prev" if mode == "prev" else "deck-fade-in")
        self._pulse_widget_class(grid, cls, duration_ms=260)

    def _flash_tile(self, key_num, cls="hw-press", duration_ms=300):
        tile = self.tiles.get(key_num)
        if tile is not None:
            self._pulse_widget_class(tile, cls, duration_ms=duration_ms)

    def _is_key_populated(self, key_num):
        item = self.keys.get(str(key_num), {})
        if item.get("kind", "none") != "none":
            return True
        if str(item.get("icon", "") or "").strip():
            return True
        lbl = str(item.get("label", "") or "").strip()
        return bool(lbl) and not bool(re.fullmatch(r"(?:tecla|key)\s+\d+", lbl, re.IGNORECASE))

    def _on_tile_drag_prepare(self, _src, key_num):
        if not self._is_key_populated(key_num):
            return None
        self._drag_function = None
        self._drag_widget_type = None
        self._drag_source_side = None
        self._drag_source_key = key_num
        val = GObject.Value(str, f"mirabox-key:{key_num}")
        return Gdk.ContentProvider.new_for_value(val)

    def _on_tile_drag_begin(self, src, key_num, tile_btn):
        # Capture crisp full-opacity preview BEFORE dimming the source tile
        preview_path = core.CONFIG_DIR / f"preview-{key_num}.jpg"
        try:
            if preview_path.is_file():
                tex = Gdk.Texture.new_from_filename(str(preview_path))
                src.set_icon(tex, tex.get_width() // 2, tex.get_height() // 2)
            else:
                src.set_icon(Gtk.WidgetPaintable.new(tile_btn), 44, 44)
        except Exception:
            pass
        tile_btn.add_css_class("dragging")

    def _on_tile_drag_end(self, tile_btn):
        tile_btn.remove_css_class("dragging")
        self._drag_source_key = None

    def _on_side_drag_prepare(self, _src, slot):
        wcfg = self._get_side_widgets_cfg()[str(slot)]
        if wcfg.get("type") == "none":
            return None
        self._drag_function = None
        self._drag_widget_type = None
        self._drag_source_key = None
        self._drag_source_side = slot
        val = GObject.Value(str, f"mirabox-side:{slot}")
        return Gdk.ContentProvider.new_for_value(val)

    def _on_side_drag_begin(self, src, slot, btn):
        preview_path = core.CONFIG_DIR / f"side-{slot}.jpg"
        try:
            if preview_path.is_file():
                tex = Gdk.Texture.new_from_filename(str(preview_path))
                src.set_icon(tex, tex.get_width() // 2, tex.get_height() // 2)
            else:
                src.set_icon(Gtk.WidgetPaintable.new(btn), 39, 39)
        except Exception:
            pass
        btn.add_css_class("dragging")

    def _on_side_drag_end(self, btn):
        btn.remove_css_class("dragging")
        self._drag_source_side = None

    def _handle_side_drag_enter(self, slot, btn):
        if self._drag_source_side is not None:
            if self._drag_source_side == slot:
                btn.remove_css_class("drop-hover")
                return Gdk.DragAction(0)
            btn.add_css_class("drop-hover")
            return Gdk.DragAction.MOVE
        if self._drag_source_key is not None:
            if self.keys[str(self._drag_source_key)].get("kind") == "widget":
                btn.add_css_class("drop-hover")
                return Gdk.DragAction.MOVE
            btn.remove_css_class("drop-hover")
            return Gdk.DragAction(0)
        if self._drag_widget_type is not None:
            btn.add_css_class("drop-hover")
            return Gdk.DragAction.COPY
        btn.remove_css_class("drop-hover")
        return Gdk.DragAction(0)

    def _handle_side_drop(self, slot, btn, value=None):
        btn.remove_css_class("drop-hover")
        # 1) Library widget -> side slot
        wtype = self._drag_widget_type
        if wtype is None and isinstance(value, str) and value.startswith("mirabox-widget:"):
            wtype = value.split(":", 1)[1]
        if wtype:
            self._drag_widget_type = None
            return self._assign_widget_to_side(slot, wtype)
        # 2) Side slot -> side slot
        src_side = self._drag_source_side
        if src_side is None and isinstance(value, str) and value.startswith("mirabox-side:"):
            try:
                src_side = int(value.split(":", 1)[1])
            except ValueError:
                src_side = None
        if src_side is not None:
            self._drag_source_side = None
            return self._move_or_swap_side_to_side(src_side, slot)
        # 3) Main key (widget) -> side slot
        src_key = self._drag_source_key
        if src_key is None and isinstance(value, str) and value.startswith("mirabox-key:"):
            try:
                src_key = int(value.split(":", 1)[1])
            except ValueError:
                src_key = None
        if src_key is not None:
            self._drag_source_key = None
            return self._move_or_swap_key_side(src_key, slot, direction="key_to_side")
        if self._drag_function is not None:
            self._toast(tr("La barra lateral solo acepta widgets"))
        return False

    def _handle_tile_drag_enter(self, key_num, tile_btn):
        if self._drag_source_key is not None:
            if self._drag_source_key == key_num:
                tile_btn.remove_css_class("drop-hover")
                return Gdk.DragAction(0)
            tile_btn.add_css_class("drop-hover")
            return Gdk.DragAction.MOVE
        if self._drag_source_side is not None:
            target_item = self.keys[str(key_num)]
            if target_item.get("kind") == "widget" or not self._is_key_populated(key_num):
                tile_btn.add_css_class("drop-hover")
                return Gdk.DragAction.MOVE
            tile_btn.remove_css_class("drop-hover")
            return Gdk.DragAction(0)
        if self._drag_widget_type is not None or self._drag_function is not None:
            tile_btn.add_css_class("drop-hover")
            return Gdk.DragAction.COPY
        tile_btn.remove_css_class("drop-hover")
        return Gdk.DragAction(0)

    def _handle_tile_drop(self, key_num, tile_btn, value=None):
        tile_btn.remove_css_class("drop-hover")
        # 1) Library widget -> main key
        wtype = self._drag_widget_type
        if wtype is None and isinstance(value, str) and value.startswith("mirabox-widget:"):
            wtype = value.split(":", 1)[1]
        if wtype:
            self._drag_widget_type = None
            return self._assign_widget_to_key(key_num, wtype)
        # 2) Side widget -> main key
        src_side = self._drag_source_side
        if src_side is None and isinstance(value, str) and value.startswith("mirabox-side:"):
            try:
                src_side = int(value.split(":", 1)[1])
            except ValueError:
                src_side = None
        if src_side is not None:
            self._drag_source_side = None
            return self._move_or_swap_key_side(key_num, src_side, direction="side_to_key")
        # 3) Main key -> main key
        src_key = self._drag_source_key
        if src_key is None and isinstance(value, str) and value.startswith("mirabox-key:"):
            try:
                src_key = int(value.split(":", 1)[1])
            except ValueError:
                src_key = None
        if src_key is not None:
            self._drag_source_key = None
            return self._move_or_swap_key(src_key, key_num)
        return self._drop_on_key(key_num)

    def _assign_widget_to_key(self, key_num, wtype):
        if not (1 <= key_num <= KEYS):
            return False
        wcfg = core.normalize_widget_cfg({"type": wtype}, fallback_type=wtype)
        label = dict(core.SIDE_WIDGET_TYPES).get(wcfg["type"], wcfg["type"])
        item = self.keys[str(key_num)]
        item["kind"] = "widget"
        item["label"] = label[:30]
        item["value"] = ""
        item["widget"] = wcfg
        self.selected_key = key_num
        self._key_widget_sigs.pop(key_num, None)
        self._alert_tracker.reset(f"key:{key_num}")
        core.save_profile(self.data)
        self._request_side_poll(force_weather=(wtype == "weather"))
        self._refresh_keys()
        self._refresh_side_widgets(force=True, upload=True)
        self._refresh_properties()
        self._schedule_upload()
        self._flash_tile(key_num, "drop-pop", duration_ms=360)
        msg = tr("Widget «{label}» asignado a tecla {n}", label=tr(label), n=key_num)
        self._set_status(msg)
        self._toast(msg)
        return True

    def _assign_widget_to_side(self, slot, wtype):
        if not (1 <= slot <= core.SIDE_SLOTS):
            return False
        cur_map = self._get_side_widgets_cfg()
        color = cur_map[str(slot)].get("color", "#54a9e8")
        wcfg = core.normalize_widget_cfg({"type": wtype, "color": color}, fallback_type=wtype, fallback_color=color)
        label = dict(core.SIDE_WIDGET_TYPES).get(wcfg["type"], wcfg["type"])
        self.data["settings"]["side_widgets"][str(slot)] = wcfg
        self._side_sigs.pop(slot, None)
        self._alert_tracker.reset(f"side:{slot}")
        core.save_profile(self.data)
        self._request_side_poll(force_weather=(wtype == "weather"))
        self._refresh_side_widgets(force=True, upload=True)
        if slot in self.side_tiles:
            self._pulse_widget_class(self.side_tiles[slot], "drop-pop", duration_ms=360)
        msg = tr("Widget «{label}» asignado al slot lateral {n}", label=tr(label), n=slot)
        self._set_status(msg)
        self._toast(msg)
        return True

    def _move_or_swap_side_to_side(self, src_slot, dst_slot):
        if src_slot == dst_slot or not (1 <= src_slot <= core.SIDE_SLOTS and 1 <= dst_slot <= core.SIDE_SLOTS):
            return False
        cfg_map = self._get_side_widgets_cfg()
        a = dict(cfg_map[str(src_slot)])
        b = dict(cfg_map[str(dst_slot)])
        cfg_map[str(dst_slot)] = a
        cfg_map[str(src_slot)] = b
        self._side_sigs.pop(src_slot, None)
        self._side_sigs.pop(dst_slot, None)
        self._alert_tracker.reset(f"side:{src_slot}")
        self._alert_tracker.reset(f"side:{dst_slot}")
        core.save_profile(self.data)
        self._refresh_side_widgets(force=True, upload=True)
        self._pulse_widget_class(self.side_tiles[dst_slot], "drop-pop", duration_ms=360)
        self._pulse_widget_class(self.side_tiles[src_slot], "drop-pop", duration_ms=360)
        msg = tr("Widgets intercambiados")
        self._set_status(msg)
        self._toast(msg)
        return True

    def _move_or_swap_key_side(self, key_num, side_slot, direction="key_to_side"):
        if not (1 <= key_num <= KEYS and 1 <= side_slot <= core.SIDE_SLOTS):
            return False
        k_item = self.keys[str(key_num)]
        side_map = self._get_side_widgets_cfg()
        s_cfg = dict(side_map[str(side_slot)])
        key_is_widget = k_item.get("kind") == "widget"
        key_is_pop = self._is_key_populated(key_num)
        side_is_empty = s_cfg.get("type") == "none"

        if direction == "key_to_side" and not key_is_widget:
            self._toast(tr("La barra lateral solo acepta widgets"))
            return False
        if direction == "side_to_key" and key_is_pop and not key_is_widget:
            self._toast(tr("Solo puedes intercambiar widgets entre teclas y barra lateral"))
            return False

        if key_is_widget:
            k_wcfg = core.normalize_widget_cfg(k_item.get("widget"), fallback_type="clock")
            side_map[str(side_slot)] = k_wcfg
            if side_is_empty:
                self.keys[str(key_num)] = core.key_default(key_num)
                msg = tr("Widget movido al slot lateral {n}", n=side_slot)
            else:
                k_item["widget"] = s_cfg
                k_item["label"] = dict(core.SIDE_WIDGET_TYPES).get(s_cfg["type"], "Widget")[:30]
                msg = tr("Widgets intercambiados")
        else:
            # side_to_key into empty key
            self.keys[str(key_num)] = {
                "label": dict(core.SIDE_WIDGET_TYPES).get(s_cfg["type"], "Widget")[:30],
                "kind": "widget",
                "value": "",
                "icon": "",
                "widget": s_cfg,
            }
            side_map[str(side_slot)] = core.normalize_widget_cfg({"type": "none"}, fallback_type="none")
            msg = tr("Widget movido a tecla {n}", n=key_num)

        self.selected_key = key_num
        self._key_widget_sigs.pop(key_num, None)
        self._side_sigs.pop(side_slot, None)
        self._alert_tracker.reset(f"key:{key_num}")
        self._alert_tracker.reset(f"side:{side_slot}")
        core.save_profile(self.data)
        self._request_side_poll()
        self._refresh_keys()
        self._refresh_side_widgets(force=True, upload=True)
        self._refresh_properties()
        self._schedule_upload()
        self._flash_tile(key_num, "drop-pop", duration_ms=360)
        self._pulse_widget_class(self.side_tiles[side_slot], "drop-pop", duration_ms=360)
        self._set_status(msg)
        self._toast(msg)
        return True

    def _move_or_swap_key(self, src_key, dst_key):
        if src_key == dst_key or not (1 <= src_key <= KEYS and 1 <= dst_key <= KEYS):
            return False
        src_item = json.loads(json.dumps(self.keys[str(src_key)]))
        dst_item = json.loads(json.dumps(self.keys[str(dst_key)]))
        dst_was_populated = self._is_key_populated(dst_key)
        self.keys[str(dst_key)] = src_item
        self.keys[str(src_key)] = dst_item if dst_was_populated else core.key_default(src_key)
        self._key_widget_sigs.pop(src_key, None)
        self._key_widget_sigs.pop(dst_key, None)
        self._alert_tracker.reset(f"key:{src_key}")
        self._alert_tracker.reset(f"key:{dst_key}")
        self.selected_key = dst_key
        core.save_profile(self.data)
        self._refresh_keys()
        self._refresh_side_widgets(force=True, upload=False)
        self._refresh_properties()
        self._schedule_upload()
        self._flash_tile(dst_key, "drop-pop", duration_ms=360)
        if dst_was_populated:
            self._flash_tile(src_key, "drop-pop", duration_ms=360)
            msg = tr("Teclas {a} y {b} intercambiadas", a=src_key, b=dst_key)
        else:
            msg = tr("Tecla {a} movida a tecla {b}", a=src_key, b=dst_key)
        self._set_status(msg)
        self._toast(msg)
        return True

    def _drop_on_key(self, key_num):
        function = self._drag_function
        self._drag_function = None
        if function is None:
            return False
        self.selected_key = key_num
        self._assign_function(*function)
        self._flash_tile(key_num, "drop-pop", duration_ms=360)
        return True

    def _build_inspector(self):
        card = _box(spacing=12)
        card.add_css_class("card")
        card.add_css_class("inspector-card")
        self.props_card = card

        # Inspector header: key title + compact icon actions
        head = _box(horizontal=True, spacing=6)
        self.props_title = _label("Tecla 1", cls="heading", xalign=0.0)
        self.props_title.set_hexpand(True)
        head.append(self.props_title)

        self.test_button = _icon_button("media-playback-start-symbolic", tr("Probar acción de esta tecla"), lambda: (self._flash_tile(self.selected_key, "hw-press", 300), self.run_action(self.selected_key)))
        self.copy_button = _icon_button("edit-copy-symbolic", tr("Copiar configuración de tecla"), self._copy_key)
        self.paste_button = _icon_button("edit-paste-symbolic", tr("Pegar en esta tecla"), self._paste_key)
        self.paste_button.set_sensitive(False)
        self.delete_button = _icon_button("user-trash-symbolic", tr("Limpiar tecla"), self._delete_key, ["flat", "destructive-action"])
        head.append(self.test_button)
        head.append(self.copy_button)
        head.append(self.paste_button)
        head.append(self.delete_button)
        card.append(head)

        body = _box(horizontal=True, spacing=16)

        # Left column: icon preview + compact change/clear controls
        icon_col = _box(spacing=6)
        icon_col.set_valign(Gtk.Align.CENTER)
        icon_col.set_size_request(104, -1)

        self.icon_preview_img = Gtk.Image()
        self.icon_preview_img.set_pixel_size(56)
        self.icon_preview_btn = Gtk.Button()
        self.icon_preview_btn.add_css_class("icon-preview-btn")
        self.icon_preview_btn.set_tooltip_text(tr("Elegir icono…"))
        self.icon_preview_btn.set_child(self.icon_preview_img)
        self.icon_preview_btn.set_halign(Gtk.Align.CENTER)
        self.icon_preview_btn.connect("clicked", lambda *_a: self._choose_icon())
        icon_col.append(self.icon_preview_btn)

        icon_btns = _box(horizontal=True, spacing=4)
        icon_btns.set_halign(Gtk.Align.CENTER)
        self.icon_button = Gtk.Button(label=tr("Icono…"))
        self.icon_button.add_css_class("flat")
        self.icon_button.set_tooltip_text(tr("Elegir imagen para esta tecla"))
        self.icon_button.connect("clicked", lambda *_a: self._choose_icon())
        self.clear_icon_btn = _icon_button("edit-clear-symbolic", tr("Quitar icono"), self._clear_icon)
        icon_btns.append(self.icon_button)
        icon_btns.append(self.clear_icon_btn)
        icon_col.append(icon_btns)
        body.append(icon_col)

        # Right column: native Libadwaita boxed-list form
        form_box = Gtk.ListBox()
        form_box.set_selection_mode(Gtk.SelectionMode.NONE)
        form_box.add_css_class("boxed-list")
        form_box.set_hexpand(True)
        form_box.set_valign(Gtk.Align.CENTER)

        self.title_entry = Adw.EntryRow(title=tr("Título"))
        self.title_entry.set_show_apply_button(False)
        self.title_entry.connect("changed", lambda *_a: self._property_changed())
        form_box.append(self.title_entry)

        self.function_dropdown = Adw.ComboRow(title=tr("Acción"))
        self.function_dropdown.set_model(Gtk.StringList.new(self._kind_labels))
        _enable_combo_search(self.function_dropdown)
        self.function_dropdown.connect("notify::selected", self._on_kind_changed)
        form_box.append(self.function_dropdown)

        self.value_entry = Adw.EntryRow(title=tr("Valor / Destino"))
        self.value_entry.set_show_apply_button(False)
        self.value_entry.connect("changed", lambda *_a: self._property_changed())
        self.flow_button = Gtk.Button(label=tr("Editar pasos…"))
        self.flow_button.set_valign(Gtk.Align.CENTER)
        self.flow_button.set_visible(False)
        self.flow_button.connect("clicked", lambda *_a: self._open_flow_dialog())
        self.value_entry.add_suffix(self.flow_button)
        form_box.append(self.value_entry)

        self.widget_row = Adw.ActionRow(title=tr("Widget en vivo"), subtitle="—")
        self.widget_cfg_btn = Gtk.Button(label=tr("Configurar widget…"))
        self.widget_cfg_btn.set_valign(Gtk.Align.CENTER)
        self.widget_cfg_btn.connect("clicked", lambda *_a: self._open_widget_dialog("key", self.selected_key))
        self.widget_row.add_suffix(self.widget_cfg_btn)
        self.widget_row.set_visible(False)
        form_box.append(self.widget_row)

        self._scene_target_values = []
        self.scene_target_row = Adw.ComboRow(title=tr("Escena destino"))
        _enable_combo_search(self.scene_target_row)
        self.scene_target_row.connect("notify::selected", self._on_scene_target_changed)
        self.scene_target_row.set_visible(False)
        form_box.append(self.scene_target_row)

        body.append(form_box)
        card.append(body)
        return card

    # ------------------------------------------------------------------
    # right sidebar — grouped action library
    # ------------------------------------------------------------------
    def _build_library_panel(self):
        panel = _box(spacing=10)
        panel.add_css_class("app-sidebar")
        panel.add_css_class("right")

        top = _box(spacing=8)
        top.set_margin_top(12)
        top.set_margin_start(14)
        top.set_margin_end(14)
        top.append(_label(tr("Acciones"), cls="heading", xalign=0.0))

        self.function_search = Gtk.SearchEntry()
        self.function_search.set_placeholder_text(tr("Buscar acción…"))
        self.function_search.connect("search-changed", lambda *_a: self._fill_library())
        top.append(self.function_search)

        self.category_dropdown = Gtk.DropDown.new_from_strings([tr(c) for c in CATEGORIES])
        self.category_dropdown.connect("notify::selected", lambda *_a: self._fill_library())
        self.category_dropdown.set_selected(0)
        top.append(self.category_dropdown)
        panel.append(top)

        self.library_list = Gtk.ListBox()
        self.library_list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.library_list.add_css_class("navigation-sidebar")
        self.library_list.connect("row-activated", lambda *_a: self._assign_selected_row())

        lib_scroll = Gtk.ScrolledWindow()
        lib_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        lib_scroll.set_vexpand(True)
        lib_scroll.set_hexpand(True)
        lib_scroll.set_margin_bottom(8)
        lib_scroll.set_child(self.library_list)
        panel.append(lib_scroll)
        return panel

    def _toggle_category(self, group):
        if group in self._expanded_groups:
            self._expanded_groups.discard(group)
            expanded = False
        else:
            self._expanded_groups.add(group)
            expanded = True
        widgets = self._category_widgets.get(group)
        if widgets is not None:
            revealer, chev, hdr_btn = widgets
            revealer.set_reveal_child(expanded)
            if expanded:
                chev.add_css_class("expanded")
            else:
                chev.remove_css_class("expanded")
            hdr_btn.set_tooltip_text(f"{'Ocultar' if expanded else 'Mostrar'} {group}")
            return
        self._fill_library()

    def _fill_library(self):
        _clear_listbox(self.library_list)
        self.visible_functions = []
        self._row_to_function = {}
        self._category_widgets = {}

        cat_idx = self.category_dropdown.get_selected()
        category = CATEGORIES[cat_idx] if 0 <= cat_idx < len(CATEGORIES) else "Todas"
        query = self.function_search.get_text().strip().casefold()
        force_expand = bool(query) or category != "Todas"

        # Build unified catalog grouped by category preserving declaration order
        widget_entries = [
            ("Widgets", wlabel, "widget", wtype, None, widgets.WIDGET_ICONS.get(wtype, "preferences-system-time-symbolic"))
            for wtype, wlabel in core.SIDE_WIDGET_TYPES
            if wtype != "none"
        ]
        entries = widget_entries + [
            (group, label, kind, None, None, FUNCTION_ICONS.get(kind, "application-x-executable-symbolic"))
            for group, label, kind in FUNCTIONS
            if kind != "widget"
        ] + list(QUICK_ACTIONS)

        grouped = {}
        for entry in entries:
            group, label, kind, default_value, _icon_stem, _sym_icon = entry
            if category != "Todas" and category != group:
                continue
            if query and query not in f"{group} {label} {default_value or ''}".casefold():
                continue
            grouped.setdefault(group, []).append(entry)

        anim_ok = _animations_enabled()
        for group, items in grouped.items():
            expanded = force_expand or (group in self._expanded_groups)

            header_row = Gtk.ListBoxRow()
            header_row.set_selectable(False)
            header_row.set_activatable(False)
            header_row.add_css_class("section-header-row")

            hdr_btn = Gtk.Button()
            hdr_btn.add_css_class("flat")
            hdr_btn.add_css_class("cat-header-btn")
            hdr_btn.set_hexpand(True)
            hdr_btn.set_tooltip_text(f"{tr('Ocultar' if expanded else 'Mostrar')} {tr(group)}")

            hdr_box = _box(horizontal=True, spacing=8)
            cat_icon = Gtk.Image.new_from_icon_name(CATEGORY_ICONS.get(group, "view-list-symbolic"))
            cat_icon.set_pixel_size(14)
            cat_icon.add_css_class("dim-label")
            hdr_box.append(cat_icon)

            cat_lbl = _label(tr(group).upper(), cls="section-kicker", xalign=0.0)
            cat_lbl.set_hexpand(True)
            hdr_box.append(cat_lbl)

            count_lbl = _label(str(len(items)), cls="cat-count")
            count_lbl.set_valign(Gtk.Align.CENTER)
            hdr_box.append(count_lbl)

            chev = Gtk.Image.new_from_icon_name("pan-end-symbolic")
            chev.set_pixel_size(14)
            chev.add_css_class("dim-label")
            chev.add_css_class("cat-chevron")
            if expanded:
                chev.add_css_class("expanded")
            hdr_box.append(chev)

            hdr_btn.set_child(hdr_box)
            hdr_btn.connect("clicked", lambda *_a, g=group: self._toggle_category(g))
            header_row.set_child(hdr_btn)
            self.library_list.append(header_row)

            # Animated accordion container using native Gtk.Revealer
            group_row = Gtk.ListBoxRow()
            group_row.set_selectable(False)
            group_row.set_activatable(False)
            group_row.add_css_class("cat-group-row")

            revealer = Gtk.Revealer()
            revealer.set_transition_type(Gtk.RevealerTransitionType.SLIDE_DOWN if anim_ok else Gtk.RevealerTransitionType.NONE)
            revealer.set_transition_duration(200 if anim_ok else 0)

            items_box = _box(spacing=1)
            for entry in items:
                _grp, label, kind, default_value, _icon_stem, sym_icon = entry
                self.visible_functions.append(entry)

                content = _box(horizontal=True, spacing=10)
                content.add_css_class("action-row")

                icon = Gtk.Image.new_from_icon_name(sym_icon)
                icon.set_pixel_size(16)
                icon.add_css_class("dim-label")
                content.append(icon)

                lbl = _label(tr(label), xalign=0.0)
                lbl.set_hexpand(True)
                lbl.set_ellipsize(3)
                content.append(lbl)

                add_btn = _icon_button(
                    "list-add-symbolic",
                    tr("Asignar «{label}» a la tecla seleccionada", label=tr(label)),
                    lambda ent=entry: (self._assign_function(*ent), self._flash_tile(self.selected_key, "drop-pop", 360)),
                )
                add_btn.set_opacity(0.7)
                content.append(add_btn)

                tip = (
                    tr("{label} — arrastra a una tecla o barra lateral, o pulsa +", label=tr(label))
                    if kind == "widget"
                    else (f"{tr(label)} — {default_value}" if default_value else tr("{label} — arrastra a una tecla o pulsa +", label=tr(label)))
                )
                content.set_tooltip_text(tip)

                drag = Gtk.DragSource(actions=Gdk.DragAction.COPY)
                drag.connect("prepare", lambda *_a, ent=entry: self._on_library_drag(*ent))
                drag.connect("drag-end", lambda *_a: self._on_library_drag_end())
                drag.connect("drag-cancel", lambda *_a: self._on_library_drag_end() or False)
                content.add_controller(drag)

                items_box.append(content)

            revealer.set_child(items_box)
            revealer.set_reveal_child(expanded)
            group_row.set_child(revealer)
            self.library_list.append(group_row)
            self._category_widgets[group] = (revealer, chev, hdr_btn)

    def _on_library_drag(self, group, label, kind, default_value=None, icon_stem=None, sym_icon=None):
        self._drag_source_key = None
        self._drag_source_side = None
        if kind == "widget" and default_value:
            self._drag_function = None
            self._drag_widget_type = str(default_value)
            val = GObject.Value(str, f"mirabox-widget:{default_value}")
            return Gdk.ContentProvider.new_for_value(val)
        self._drag_widget_type = None
        self._drag_function = (group, label, kind, default_value, icon_stem, sym_icon)
        val = GObject.Value(str, kind)
        return Gdk.ContentProvider.new_for_value(val)

    def _on_library_drag_end(self):
        self._drag_function = None
        self._drag_widget_type = None

    # ------------------------------------------------------------------
    # property / device getters
    # ------------------------------------------------------------------
    @property
    def scene(self):
        return self.data["scenes"][self.data["selected_scene"]]

    @property
    def page(self):
        scene = self.scene
        scene["page"] = max(0, min(scene["page"], len(scene["pages"]) - 1))
        return scene["pages"][scene["page"]]

    @property
    def keys(self):
        return self.page["keys"]

    # ------------------------------------------------------------------
    # refresh views
    # ------------------------------------------------------------------
    def _refresh_all(self):
        self._refresh_scenes_panel()
        self._refresh_page_pills()
        self._refresh_keys()
        self._refresh_side_widgets(force=True, upload=False)
        self._refresh_properties()
        self._fill_library()
        self.scene_heading.set_text(self.data["selected_scene"])
        page_name = self.page.get("name") or tr("Página {n}", n=self.scene["page"] + 1)
        m_page = re.fullmatch(r"(?:Página|Page)\s+(\d+)", page_name.strip(), re.IGNORECASE)
        if m_page:
            page_name = tr("Página {n}", n=m_page.group(1))
        self.page_chip.set_text(page_name)

        linked = self.scene.get("linked_app", "").strip()
        self.link_entry.set_text(linked)
        self.link_expander.set_subtitle(tr("Vinculada a: {proc}", proc=linked) if linked else tr("Sin vincular"))
        self._schedule_upload()

    def _refresh_scenes_panel(self):
        _clear_listbox(self.scene_list)
        self._scene_rows = []
        self._scene_row_names = []
        names = list(self.data["scenes"].keys())
        selected = self.data["selected_scene"]
        for name in names:
            row = Gtk.ListBoxRow()
            content = _box(spacing=2)
            content.set_margin_top(6)
            content.set_margin_bottom(6)
            content.set_margin_start(6)
            content.set_margin_end(6)

            lbl = _label(name, xalign=0.0)
            lbl.set_ellipsize(3)
            content.append(lbl)

            linked = self.data["scenes"][name].get("linked_app", "").strip()
            if linked:
                sub = _label(f"App: {linked}", cls="caption dim-label", xalign=0.0)
                sub.set_ellipsize(3)
                content.append(sub)

            row.set_child(content)
            self.scene_list.append(row)
            self._scene_rows.append(row)
            self._scene_row_names.append(name)

        self.scene_count.set_text(str(len(names)))
        try:
            idx = names.index(selected)
            self.scene_list.select_row(self._scene_rows[idx])
        except (ValueError, IndexError):
            pass

    def _on_scene_rows_changed(self, listbox, *_args):
        selected = listbox.get_selected_row()
        if selected is None:
            return
        try:
            idx = self._scene_rows.index(selected)
        except ValueError:
            return
        if idx >= len(self._scene_row_names):
            return
        name = self._scene_row_names[idx]
        if name != self.data["selected_scene"]:
            self._last_activity_ts = time.monotonic()
            self.data["selected_scene"] = name
            core.save_profile(self.data)
            self._refresh_all()

    def _refresh_page_pills(self):
        _clear_box(self.page_pills)
        pages = self.scene["pages"]
        for idx, _page in enumerate(pages):
            btn = Gtk.Button(label=str(idx + 1))
            btn.set_tooltip_text(f"Ir a página {idx + 1}")
            if idx == self.scene["page"]:
                btn.add_css_class("suggested-action")
            btn.connect("clicked", lambda *_a, n=idx: self._goto_page(n))
            self.page_pills.append(btn)
        multi = len(pages) > 1
        if getattr(self, "prev_page", None) is not None:
            self.prev_page.set_sensitive(multi)
        if getattr(self, "next_page", None) is not None:
            self.next_page.set_sensitive(multi)
        if getattr(self, "delete_page_btn", None) is not None:
            self.delete_page_btn.set_sensitive(multi)

    def _refresh_keys(self):
        snap = self._get_side_snapshot()
        sname = self.data.get("selected_scene", "")
        pnum = (self.scene.get("page", 0) if self.data.get("scenes") else 0) + 1
        for i, tile in self.tiles.items():
            tile.remove_css_class("selected")
            if i == self.selected_key:
                tile.add_css_class("selected")
            item = self.keys[str(i)]
            # Reuse the persistent Gtk.Image child so selection updates never
            # destroy the widget under an active mouse/drag gesture.
            image = self.tile_images.get(i)
            if image is None:
                image = Gtk.Image()
                image.set_pixel_size(84)
                tile.set_child(image)
                self.tile_images[i] = image
            is_widget = item.get("kind") == "widget"
            if is_widget:
                wcfg = core.normalize_widget_cfg(item.get("widget"), fallback_type="clock")
                ae = widgets.evaluate_widget_alert(wcfg, snap, slot_key=f"key:{i}")
                type_label = dict(core.SIDE_WIDGET_TYPES).get(wcfg["type"], wcfg["type"])
                tip = f"{tr('Tecla {n}', n=i)} · {tr(type_label)}"
                if ae.get("is_alert") and ae.get("summary"):
                    tip = f"{tip} · {ae['summary']}"
                tile.set_tooltip_text(tip)
                self._update_alert_dot(self.tile_alert_dots.get(i), wcfg, ae)
                try:
                    path = core.render_key(i, item, self.data["settings"], snapshot=snap, scene_name=sname, page_num=pnum, blink_phase=self._blink_phase, alert_eval=ae)
                    image.set_from_file(str(path))
                except Exception:
                    pass
                continue
            self._update_alert_dot(self.tile_alert_dots.get(i), {}, {})
            label_tip = (item.get("label") or "").strip()
            tile.set_tooltip_text(f"{tr('Tecla {n}', n=i)} · {label_tip}" if label_tip else tr("Tecla {n} · Vacía", n=i))
            try:
                path = core.render_key(i, item, self.data["settings"])
                image.set_from_file(str(path))
            except Exception:
                pass

    def _refresh_properties(self):
        self._loading_props = True
        try:
            item = self.keys[str(self.selected_key)]
            kind = item.get("kind", "none")
            self.props_title.set_text(tr("Tecla {n}", n=self.selected_key))
            raw_lbl = str(item.get("label", "") or "")
            if kind == "none" and not item.get("icon") and re.fullmatch(r"(?:tecla|key)\s+\d+", raw_lbl.strip(), re.IGNORECASE):
                raw_lbl = ""
            self.title_entry.set_text(raw_lbl)
            self.value_entry.set_text(item.get("value", ""))

            idx = self._kind_list.index(kind) if kind in self._kind_list else 0
            self.function_dropdown.set_selected(idx)

            hint = tr(VALUE_HINTS.get(kind, "Valor / Destino"))
            is_widget = (kind == "widget")
            is_scene_pick = kind in ("scene", "back_scene", "folder")
            if is_widget:
                wcfg = core.normalize_widget_cfg(item.get("widget"), fallback_type="clock")
                self.value_entry.set_visible(False)
                self.scene_target_row.set_visible(False)
                self.widget_row.set_subtitle(self._widget_summary_text(wcfg))
                self.widget_row.set_visible(True)
            elif is_scene_pick:
                self.value_entry.set_visible(False)
                self.widget_row.set_visible(False)
                self._populate_scene_target_row(kind, item.get("value", ""))
                self.scene_target_row.set_visible(True)
            else:
                self.widget_row.set_visible(False)
                self.scene_target_row.set_visible(False)
                self.value_entry.set_visible(True)
                self.value_entry.set_editable(True)
                self.value_entry.set_title(hint if kind not in NO_VALUE_KINDS else tr("Parámetro (no requerido)"))
                self.value_entry.set_sensitive(kind not in NO_VALUE_KINDS)
            self.flow_button.set_visible(kind == "sequence")

            # Icon preview (recolored so dark SVGs/PNGs stay sharp)
            icon_path = item.get("icon", "")
            preview = core.CONFIG_DIR / f"preview-{self.selected_key}.jpg" if is_widget else (core.get_preview_icon_path(icon_path) if icon_path else None)
            if preview and preview.is_file():
                self.icon_preview_img.set_from_file(str(preview))
                self.clear_icon_btn.set_visible(not is_widget and bool(icon_path))
            else:
                self.icon_preview_img.set_from_icon_name(
                    FUNCTION_ICONS.get(kind, "image-x-generic-symbolic")
                )
                self.clear_icon_btn.set_visible(bool(icon_path))

            self.paste_button.set_sensitive(self._clipboard_key is not None)
        finally:
            self._loading_props = False

    # ------------------------------------------------------------------
    # status / feedback (Toasts + header pill + footer)
    # ------------------------------------------------------------------
    def _set_status(self, text):
        self._status_text = text
        if getattr(self, "status_label", None) is not None:
            self.status_label.set_text(text)

    def _toast(self, message, timeout=3):
        if self._toast_overlay is None:
            return
        toast = Adw.Toast(title=message)
        toast.set_timeout(timeout)
        self._toast_overlay.add_toast(toast)

    def _set_pill(self, state, subtitle=None):
        for cls in ("connected", "searching", "offline"):
            self.pill_dot.remove_css_class(cls)
        if state == "connected":
            self.pill_spinner.stop()
            self.pill_spinner.set_visible(False)
            self.pill_dot.set_visible(True)
            self.pill_dot.add_css_class("connected")
            self.pill_text.set_text(tr("Conectado"))
            self._window_title.set_subtitle(subtitle or DEVICE_LABEL)
        elif state == "searching":
            self.pill_dot.set_visible(False)
            self.pill_spinner.set_visible(True)
            self.pill_spinner.start()
            self.pill_text.set_text(tr("Buscando…"))
            self._window_title.set_subtitle(DEVICE_LABEL)
        else:
            self.pill_spinner.stop()
            self.pill_spinner.set_visible(False)
            self.pill_dot.set_visible(True)
            self.pill_dot.add_css_class("offline")
            self.pill_text.set_text(tr("Desconectado"))
            self._window_title.set_subtitle(f"{DEVICE_LABEL} · {tr('Sin conexión')}")

    # ------------------------------------------------------------------
    # device
    # ------------------------------------------------------------------
    def _close_device(self, restore_boot=False):
        self._cancel_sleep_timer(notify=False)
        device = self.device
        self.device = None
        self._asleep = False
        if device is not None:
            core.close_device_clean(device, self.data.get("settings"), restore_boot=restore_boot)

    def _cancel_sleep_timer(self, notify=False):
        had_timer = self._sleep_timer_id is not None
        if had_timer:
            try:
                GLib.source_remove(self._sleep_timer_id)
            except Exception:
                pass
            self._sleep_timer_id = None
        self._sleep_deadline = 0.0
        if notify and had_timer:
            msg = tr("Temporizador de reposo cancelado")
            self._set_status(msg)
            self._toast(msg, timeout=2)
        return had_timer

    def schedule_sleep(self, seconds):
        """Start a cancellable countdown that puts the MiraBox to sleep."""
        self._cancel_sleep_timer(notify=False)
        secs = max(1, int(round(seconds)))
        self._sleep_deadline = time.monotonic() + secs
        msg = tr("Reposo en {t} · pulsa de nuevo para cancelar", t=core.format_countdown(secs))
        self._set_status(msg)
        self._toast(msg, timeout=3)

        def tick():
            if not self._running or self._asleep:
                self._sleep_timer_id = None
                self._sleep_deadline = 0.0
                return False
            remaining = self._sleep_deadline - time.monotonic()
            if remaining <= 0.05:
                self._sleep_timer_id = None
                self._sleep_deadline = 0.0
                self.sleep_device()
                return False
            self._set_status(tr("Reposo en {t} · pulsa de nuevo para cancelar", t=core.format_countdown(remaining)))
            return True

        self._sleep_timer_id = GLib.timeout_add(1000, tick)

    def _check_idle_sleep(self):
        if not self._running:
            self._idle_sleep_id = None
            return False
        timeout_sec = max(0, int(self.data["settings"].get("sleep_timeout_seconds", 0) or 0))
        if (
            timeout_sec > 0
            and self.device is not None
            and not self._asleep
            and self._sleep_timer_id is None
            and (time.monotonic() - self._last_activity_ts) >= timeout_sec
        ):
            self.sleep_device()
        return True

    def sleep_device(self):
        """Turn off the LCD backlight while keeping the HID reader active so any tap wakes it."""
        self._cancel_sleep_timer(notify=False)
        self._asleep = True
        with self._side_upload_lock:
            self._pending_side_uploads.clear()
        dev = self.device
        if dev is not None:
            logging.info("Entering sleep mode (brightness=0)")
            threading.Thread(target=core.set_device_brightness, args=(dev, 0), daemon=True).start()
        self._set_status(tr("Modo reposo · pulsa cualquier tecla del MiraBox para encender"))
        if self._tray is not None:
            self._tray.notify_menu_changed()

    def wake_device(self):
        """Restore backlight brightness without running the action under the wake tap."""
        self._cancel_sleep_timer(notify=False)
        self._last_activity_ts = time.monotonic()
        was_asleep = self._asleep
        self._asleep = False
        dev = self.device
        if dev is not None:
            target_brightness = max(10, int(self.data["settings"].get("brightness", 80)))
            def do_wake():
                core.wake_device_hw(dev, target_brightness)
            threading.Thread(target=do_wake, daemon=True).start()
        if was_asleep:
            msg = tr("MiraBox encendido")
            self._set_status(msg)
            self._toast(msg, timeout=2)
            self._refresh_side_widgets(force=True, upload=True)
        if self._tray is not None:
            self._tray.notify_menu_changed()

    def _dispatcher(self, device, event):
        try:
            if self._asleep:
                visual = core.device_event_to_visual(event)
                logging.info("HID event while asleep: visual=%s event_type=%s key=%s state=%s", visual, getattr(getattr(event, "event_type", None), "name", None), getattr(event, "key", None), getattr(event, "state", None))
                if visual is not None and self._wake_tracker.allow(visual):
                    self._last_activity_ts = time.monotonic()
                    self.events.put(("wake", visual))
                return
            core.handle_device_event(
                event,
                tracker=self.tracker,
                callback=lambda key: self.events.put(("run", key)),
            )
        except Exception:
            logging.exception("Error in device event dispatcher")

    def _connect(self):
        try:
            self._close_device(restore_boot=False)
            device = core.connect(callback=self._dispatcher, settings=self.data["settings"])
            if device is None:
                self.events.put(("status", tr("No se detectó ningún MiraBox/StreamDock compatible.")))
                return
            self.device = device
            self._asleep = False
            self._last_activity_ts = time.monotonic()
            prof = dict(core.ACTIVE_DEVICE_PROFILE)
            errors, uploaded = core.upload_device_keys(
                device, lambda: self.page["keys"], self.data["settings"]
            )
            if errors:
                self.events.put(("status", f"No se pudieron cargar las teclas: {', '.join(map(str, errors))}"))
            if uploaded:
                self.events.put(("uploaded", f"Pantalla actualizada · {len(uploaded)} teclas"))
            exp = f" · {tr('Experimental')}" if not prof.get("tested", True) else ""
            sub = f"{prof['name']} ({prof['vid']:04X}:{prof['pid']:04X}){exp}"
            self.events.put(("connected", sub))
            GLib.idle_add(lambda p=prof: (self._apply_device_profile(p), self._refresh_side_widgets(force=True, upload=True)) and False)
        except Exception as exc:
            self.events.put(("status", str(exc)))

    def _on_reconnect(self):
        self._set_pill("searching")
        self._set_status("Reconectando…")
        threading.Thread(target=self._connect, daemon=True).start()

    def _upload_once(self):
        self._upload_timer = None
        device = self.device
        if not device:
            return False
        keys_snapshot = {k: dict(v) for k, v in self.page["keys"].items()}
        settings_snapshot = dict(self.data["settings"])
        snap = self._get_side_snapshot()
        sname = self.data.get("selected_scene", "")
        pnum = (self.scene.get("page", 0) if self.data.get("scenes") else 0) + 1
        blink_now = self._blink_phase
        self._refresh_side_widgets(force=True, upload=False)

        def push_all():
            try:
                errors, uploaded = core.upload_device_keys(
                    device, keys_snapshot, settings_snapshot,
                    snapshot=snap, scene_name=sname, page_num=pnum, blink_phase=blink_now,
                )
                if errors:
                    self.events.put(("uploaded", f"No se pudieron cargar las teclas: {', '.join(map(str, errors))}"))
                elif uploaded:
                    self.events.put(("uploaded", f"Pantalla actualizada · {len(uploaded)} teclas"))
                if not self._asleep:
                    side_items = []
                    for s in range(1, core.SIDE_SLOTS + 1):
                        p = core.CONFIG_DIR / f"side-{s}.jpg"
                        if p.is_file():
                            side_items.append((s, p))
                    if side_items:
                        core.upload_side_widgets(device, side_items)
            except Exception as exc:
                self.events.put(("status", f"No se pudo refrescar el MiraBox: {exc}"))

        threading.Thread(target=push_all, daemon=True).start()
        return False

    def _schedule_upload(self):
        if self._upload_timer is not None:
            try:
                GLib.source_remove(self._upload_timer)
            except Exception:
                pass
        self._upload_timer = GLib.timeout_add(120, self._upload_once)

    # ------------------------------------------------------------------
    # event drain
    # ------------------------------------------------------------------
    def _drain_events(self):
        if not self._running:
            return False
        try:
            while True:
                kind, payload = self.events.get_nowait()
                if kind == "run":
                    self._last_activity_ts = time.monotonic()
                    self._flash_tile(payload, "hw-press", duration_ms=300)
                    self.run_action(payload)
                elif kind == "wake":
                    self.wake_device()
                elif kind == "action_ok":
                    self._set_status(payload)
                elif kind == "action_error":
                    self._set_status(payload)
                    self._toast(payload, timeout=4)
                elif kind == "connected":
                    self._set_pill("connected", payload)
                    self._set_status(payload)
                elif kind == "uploaded":
                    self._set_status(payload)
                elif kind == "status":
                    self._set_pill("offline")
                    self._set_status(payload)
                elif kind == "update_available":
                    self._show_update_banner(payload)
                    if self._splash is not None:
                        self._splash.set_status(tr("Nueva versión disponible: {v}", v=payload["latest"]))
                elif kind == "update_auto_none":
                    if self._splash is not None:
                        self._splash.set_status(tr("Versión {v} al día", v=core.get_app_version()))
                elif kind == "update_auto_failed":
                    if self._splash is not None:
                        self._splash.set_status(tr("Conectando dispositivo…"))
                elif kind == "update_manual_none":
                    msg = tr("MiraBox Control v{v} está al día", v=core.get_app_version())
                    self._set_status(msg)
                    self._toast(msg)
                elif kind == "update_progress":
                    self._set_status(payload)
                    self._update_banner.set_title(payload)
                elif kind == "update_installed":
                    self._update_busy = False
                    self._update_banner.set_revealed(False)
                    self._set_status("Actualización instalada · reinicia para aplicar")
                    self._confirm(
                        "Actualización instalada",
                        "La nueva versión se ha instalado correctamente. ¿Quieres reiniciar MiraBox Control ahora?",
                        self._relaunch_app,
                        ok_text="Reiniciar ahora",
                    )
                elif kind == "update_error":
                    self._update_busy = False
                    self._set_status(payload)
                    if self._pending_update is not None:
                        self._show_update_banner(self._pending_update)
                    self._show_info("Actualización", payload)
        except queue.Empty:
            pass
        return True

    # ------------------------------------------------------------------
    # auto-updater (Adw.Banner)
    # ------------------------------------------------------------------
    def _maybe_check_updates(self):
        if self.data["settings"].get("auto_check_updates", True):
            if self._splash is not None:
                self._splash.set_status(tr("Buscando actualizaciones…"))
            self._start_update_check(manual=False)
        elif self._splash is not None:
            self._splash.set_status(tr("Cargando perfil…"))
        return False

    def _periodic_update_check(self):
        if not self._running:
            return False
        if self.data["settings"].get("auto_check_updates", True):
            self._start_update_check(manual=False)
        return True

    def _start_update_check(self, manual=False):
        if self._update_busy:
            return
        if manual:
            self._set_status("Buscando actualizaciones…")

        def worker():
            try:
                info = core.check_for_updates()
            except Exception as exc:
                logging.warning("Update check error: %s", exc)
                if manual:
                    self.events.put(("update_error", f"No se pudo comprobar si hay actualizaciones: {exc}"))
                else:
                    self.events.put(("update_auto_failed", None))
                return
            if info is not None:
                self.events.put(("update_available", info))
            elif manual:
                self.events.put(("update_manual_none", None))
            else:
                self.events.put(("update_auto_none", None))

        threading.Thread(target=worker, daemon=True).start()

    def _show_update_banner(self, info):
        self._pending_update = info
        if self._update_banner is None:
            return
        if info.get("mode") == "git":
            self._update_banner.set_title(tr("Hay {latest} nuevos en el repositorio Git.", latest=info["latest"]))
            self._update_banner.set_button_label(tr("Actualizar (Git)"))
        else:
            self._update_banner.set_title(
                tr("Nueva versión disponible: {latest} (tienes v{current}).", latest=info["latest"], current=info["current"])
            )
            self._update_banner.set_button_label(tr("Actualizar"))
        self._update_banner.set_revealed(True)

    def _apply_pending_update(self):
        info = self._pending_update
        if not info or self._update_busy:
            return
        self._update_busy = True
        self._update_banner.set_button_label("Actualizando…")

        def worker():
            try:
                core.install_update(
                    info,
                    progress_cb=lambda msg: self.events.put(("update_progress", msg)),
                )
                self.events.put(("update_installed", info))
            except Exception as exc:
                self.events.put(("update_error", str(exc)))

        threading.Thread(target=worker, daemon=True).start()

    def _relaunch_app(self):
        self._close_device(restore_boot=False)
        if core.is_git_checkout():
            cmd = [sys.executable, str(core.APP_ROOT / "app.py")]
        else:
            cmd = [shutil.which("mirabox-control") or sys.executable]
            if cmd[0] == sys.executable:
                cmd.append(str(core.APP_ROOT / "app.py"))
        try:
            subprocess.Popen(cmd, start_new_session=True)
        except Exception as exc:
            self._show_info("No se pudo reiniciar", f"Cierra y vuelve a abrir MiraBox Control ({exc}).")
            return
        if self.app is not None:
            self.app.quit()

    # ------------------------------------------------------------------
    # physical key actions
    # ------------------------------------------------------------------
    def _action_worker(self):
        """Serialize external actions off the GTK main thread so D-Bus portals/delays never freeze UI."""
        while True:
            task = self._action_queue.get()
            if task is None:
                return
            key, label, kind, value = task
            try:
                if kind == "app":
                    core.open_app(value)
                elif kind == "command":
                    core.run_command(value)
                elif kind == "url":
                    core.open_url(value)
                elif kind == "text":
                    core.type_text(value)
                elif kind == "hotkey":
                    core.press_hotkey(value)
                elif kind == "sequence":
                    core.run_sequence(value)
                elif kind in ("media_play", "media_next", "media_prev"):
                    core.media_action(kind)
                elif kind in ("volume_up", "volume_down", "mute", "mic_mute"):
                    core.audio_action(kind)
                self.events.put(("action_ok", f"Tecla {key} · {label}"))
            except Exception as exc:
                logging.exception("Action failed for key %s (%s)", key, kind)
                self.events.put(("action_error", f"Tecla {key}: {exc}"))

    def run_action(self, key):
        item = self.keys[str(key)]
        kind = item.get("kind", "none")
        value = str(item.get("value", "") or "")
        label = item.get("label", "") or f"Tecla {key}"
        logging.info("Run key=%s label=%r kind=%s", key, label, kind)
        try:
            if kind != "sleep":
                self._last_activity_ts = time.monotonic()
            if kind == "none":
                self._set_status(f"Tecla {key} sin acción asignada")
                return
            if kind == "page_prev":
                if len(self.scene["pages"]) <= 1:
                    msg = tr("Esta escena solo tiene 1 página")
                    self._set_status(msg)
                    self._toast(msg, timeout=2)
                    return
                self._change_page(-1)
                self._set_status(f"Tecla {key} · {label}")
                return
            if kind == "page_next":
                if len(self.scene["pages"]) <= 1:
                    msg = tr("Esta escena solo tiene 1 página")
                    self._set_status(msg)
                    self._toast(msg, timeout=2)
                    return
                self._change_page(1)
                self._set_status(f"Tecla {key} · {label}")
                return
            if kind == "page_go":
                match = re.search(r"\d+", value)
                if not match:
                    msg = "Indica un número de página válido"
                    self._set_status(msg)
                    self._toast(msg, timeout=4)
                    return
                self._goto_page(max(0, int(match.group(0)) - 1))
                self._set_status(f"Tecla {key} · {label}")
                return
            if kind == "scene":
                target = value.strip()
                if target not in self.data["scenes"]:
                    msg = f"Escena no encontrada: «{target}»"
                    self._set_status(msg)
                    self._toast(msg, timeout=4)
                    return
                self._select_scene_value(target)
                self._set_status(f"Tecla {key} · {label}")
                return
            if kind == "folder":
                target = value.strip()
                if target not in self.data["scenes"]:
                    msg = f"Carpeta no encontrada: «{target}»"
                    self._set_status(msg)
                    self._toast(msg, timeout=4)
                    return
                self.data["selected_scene"] = target
                self.data["scenes"][target]["page"] = 0
                core.save_profile(self.data)
                self._refresh_all()
                self._set_status(f"Tecla {key} · {label}")
                return
            if kind == "back_scene":
                target = value.strip() or self.scene.get("parent", "")
                if target not in self.data["scenes"]:
                    msg = "No hay escena anterior asignada"
                    self._set_status(msg)
                    self._toast(msg, timeout=4)
                    return
                self._select_scene_value(target)
                self._set_status(f"Tecla {key} · {label}")
                return
            if kind == "sleep":
                if self._asleep:
                    self.wake_device()
                elif self._sleep_timer_id is not None:
                    self._cancel_sleep_timer(notify=True)
                else:
                    delay_sec = core.parse_sleep_delay(value)
                    if delay_sec > 0:
                        self.schedule_sleep(delay_sec)
                    else:
                        self.sleep_device()
                return
            if kind in ("brightness_up", "brightness_down"):
                current = int(self.data["settings"].get("brightness", 80))
                delta = 10 if kind == "brightness_up" else -10
                new_b = core.change_brightness(current, delta)
                was_asleep = self._asleep
                self._asleep = False
                self.set_brightness(new_b, wake=was_asleep)
                if was_asleep:
                    self._refresh_side_widgets(force=True, upload=True)
                return

            if kind == "widget":
                wcfg = core.normalize_widget_cfg(item.get("widget"), fallback_type="clock")
                wt = wcfg.get("type")
                if wt == "mic_audio":
                    target = "@DEFAULT_AUDIO_SINK@" if wcfg.get("mic_mode") == "vol" else "@DEFAULT_AUDIO_SOURCE@"
                    def toggle_mute():
                        if shutil.which("wpctl"):
                            subprocess.run(["wpctl", "set-mute", target, "toggle"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=2)
                        self._request_side_poll()
                    threading.Thread(target=toggle_mute, daemon=True).start()
                    self._set_status(f"Tecla {key} · {self._widget_summary_text(wcfg)}")
                elif wt == "weather":
                    self._request_side_poll(force_weather=True)
                    self._toast(tr("Actualizando clima…"), timeout=2)
                else:
                    msg = f"Tecla {key} · {self._widget_summary_text(wcfg)}"
                    self._set_status(msg)
                    self._toast(msg, timeout=2)
                return

            # External/blocking actions run serialized on the background action worker.
            self._action_queue.put((key, label, kind, value))
            self._set_status(f"Ejecutando tecla {key} · {label}…")
        except Exception as exc:
            logging.exception("Action failed for key %s", key)
            msg = f"Tecla {key}: {exc}"
            self._set_status(msg)
            self._toast(msg, timeout=4)

    def _select_scene_value(self, value):
        self._last_activity_ts = time.monotonic()
        if value in self.data["scenes"] and value != self.data["selected_scene"]:
            self.data["selected_scene"] = value
            core.save_profile(self.data)
            self._refresh_all()
            self._animate_deck("fade")
        elif value in self.data["scenes"]:
            self._refresh_all()

    def set_brightness(self, n, wake=False):
        n = max(0, min(100, int(round(n))))
        self.data["settings"]["brightness"] = n
        core.save_profile(self.data)
        dev = self.device
        if dev:
            fn = core.wake_device_hw if wake else core.set_device_brightness
            threading.Thread(target=fn, args=(dev, n), daemon=True).start()
        self._set_status(f"Brillo de teclas: {n}%")

    def _check_app_scene(self):
        if not self._running:
            return False
        if shutil.which("xdotool"):
            try:
                pid = subprocess.check_output(
                    ["xdotool", "getwindowfocus", "getwindowpid"],
                    stderr=subprocess.DEVNULL, timeout=2,
                ).decode().strip()
                proc = Path(f"/proc/{pid}/comm").read_text().strip().casefold()
                for name, scene in self.data["scenes"].items():
                    linked = scene.get("linked_app", "")
                    if linked and linked.casefold() in proc and name != self.data["selected_scene"]:
                        self.data["selected_scene"] = name
                        core.save_profile(self.data)
                        self._refresh_all()
                        break
            except Exception:
                pass
        return True

    # ------------------------------------------------------------------
    # file dialogs (Gtk.FileDialog — async, GC-safe)
    # ------------------------------------------------------------------
    def _make_file_filters(self, name=None, patterns=None, filter_specs=None):
        store = Gio.ListStore.new(Gtk.FileFilter)
        default_filter = None
        if filter_specs:
            for fname, fpats in filter_specs:
                flt = Gtk.FileFilter()
                flt.set_name(fname)
                for pat in fpats:
                    flt.add_pattern(pat)
                store.append(flt)
                if default_filter is None:
                    default_filter = flt
        elif name and patterns:
            primary = Gtk.FileFilter()
            primary.set_name(name)
            for pat in patterns:
                primary.add_pattern(pat)
            store.append(primary)
            default_filter = primary
        all_files = Gtk.FileFilter()
        all_files.set_name(tr("Todos los archivos"))
        all_files.add_pattern("*")
        store.append(all_files)
        return store, default_filter or all_files

    def _open_file_dialog(self, title, on_path, filter_name=None, patterns=None, filter_specs=None, initial_dir=None):
        if hasattr(Gtk, "FileDialog"):
            dlg = Gtk.FileDialog(title=title, modal=True)
            if filter_specs or (filter_name and patterns):
                filters, default_filter = self._make_file_filters(filter_name, patterns, filter_specs)
                dlg.set_filters(filters)
                dlg.set_default_filter(default_filter)
            if initial_dir and Path(initial_dir).is_dir():
                dlg.set_initial_folder(Gio.File.new_for_path(str(initial_dir)))
            self._active_file_dialog = dlg

            def finish(dialog, result):
                self._active_file_dialog = None
                try:
                    file = dialog.open_finish(result)
                    if file is not None and file.get_path():
                        on_path(file.get_path())
                except GLib.Error:
                    pass
                except Exception as exc:
                    logging.exception("File open failed: %s", exc)
                    self._show_info("No se pudo abrir el archivo", str(exc))

            dlg.open(self.win, None, finish)
            return

        dlg = Gtk.FileChooserNative(action=Gtk.FileChooserAction.OPEN)
        dlg.set_title(title)
        dlg.set_modal(True)
        dlg.set_transient_for(self.win)
        self._active_file_dialog = dlg

        def respond(widget, response):
            self._active_file_dialog = None
            if response != Gtk.ResponseType.ACCEPT:
                return
            try:
                file = widget.get_file()
                if file is not None and file.get_path():
                    on_path(file.get_path())
            except Exception as exc:
                logging.exception("File open failed: %s", exc)

        dlg.connect("response", respond)
        dlg.show()

    def _save_file_dialog(self, title, on_path, initial_name=None, filter_name=None, patterns=None, filter_specs=None):
        if hasattr(Gtk, "FileDialog"):
            dlg = Gtk.FileDialog(title=title, modal=True)
            if initial_name:
                dlg.set_initial_name(initial_name)
            if filter_specs or (filter_name and patterns):
                filters, default_filter = self._make_file_filters(filter_name, patterns, filter_specs)
                dlg.set_filters(filters)
                dlg.set_default_filter(default_filter)
            self._active_file_dialog = dlg

            def finish(dialog, result):
                self._active_file_dialog = None
                try:
                    file = dialog.save_finish(result)
                    if file is not None and file.get_path():
                        on_path(file.get_path())
                except GLib.Error:
                    pass
                except Exception as exc:
                    logging.exception("File save failed: %s", exc)
                    self._show_info("No se pudo guardar el archivo", str(exc))

            dlg.save(self.win, None, finish)
            return

        dlg = Gtk.FileChooserNative(action=Gtk.FileChooserAction.SAVE)
        dlg.set_title(title)
        dlg.set_modal(True)
        dlg.set_transient_for(self.win)
        self._active_file_dialog = dlg

        def respond(widget, response):
            self._active_file_dialog = None
            if response != Gtk.ResponseType.ACCEPT:
                return
            try:
                file = widget.get_file()
                if file is not None and file.get_path():
                    on_path(file.get_path())
            except Exception as exc:
                logging.exception("File save failed: %s", exc)

        dlg.connect("response", respond)
        dlg.show()

    # ------------------------------------------------------------------
    # properties actions
    # ------------------------------------------------------------------
    def _select_key(self, i):
        changed = (i != self.selected_key)
        self.selected_key = i
        self._refresh_keys()
        self._refresh_side_widgets(force=True, upload=False)
        self._refresh_properties()
        if changed and getattr(self, "props_card", None) is not None:
            self._pulse_widget_class(self.props_card, "inspector-fade", duration_ms=190)
        self._set_status(f"Tecla {i} seleccionada")

    def _populate_scene_target_row(self, kind, current_value):
        scenes = list(self.data.get("scenes", {}).keys())
        cur_val = str(current_value or "").strip()
        if kind == "back_scene":
            self.scene_target_row.set_title(tr("Escena padre"))
            parent = str(self.scene.get("parent") or "").strip()
            auto_lbl = f"{tr('Automática')} → {parent}" if parent else tr("Automática")
            values = [""]
            labels = [auto_lbl]
        else:
            self.scene_target_row.set_title(tr("Escena destino"))
            values = [""]
            labels = [tr("(Seleccionar escena)")]
        for name in scenes:
            values.append(name)
            labels.append(name)
        if cur_val and cur_val not in values:
            values.append(cur_val)
            labels.append(tr("{name} (no encontrada)", name=cur_val))
        self._scene_target_values = values
        self.scene_target_row.set_model(Gtk.StringList.new(labels))
        idx = values.index(cur_val) if cur_val in values else 0
        self.scene_target_row.set_selected(idx)

    def _on_scene_target_changed(self, *_args):
        if self._loading_props:
            return
        idx = self.scene_target_row.get_selected()
        if idx is None or idx < 0 or idx >= len(self._scene_target_values):
            return
        item = self.keys[str(self.selected_key)]
        new_val = self._scene_target_values[idx]
        if item.get("value", "") == new_val:
            return
        item["value"] = new_val
        core.save_profile(self.data)
        self._refresh_keys()
        self._schedule_upload()
        label_txt = new_val or tr("Automática") if item.get("kind") == "back_scene" else new_val
        self._set_status(f"Tecla {self.selected_key} · {label_txt}")

    def _property_changed(self):
        if self._loading_props:
            return
        item = self.keys[str(self.selected_key)]
        item["label"] = self.title_entry.get_text()[:30]
        if item.get("kind") not in ("widget", "scene", "back_scene", "folder"):
            item["value"] = self.value_entry.get_text()
        core.save_profile(self.data)
        self._refresh_keys()
        self._schedule_upload()
        self._set_status(f"Tecla {self.selected_key} · {item.get('label', '')}")

    def _on_kind_changed(self, *_args):
        if self._loading_props:
            return
        idx = self.function_dropdown.get_selected()
        if idx is None or idx < 0 or idx >= len(self._kind_list):
            return
        kind = self._kind_list[idx]
        item = self.keys[str(self.selected_key)]
        if item.get("kind") == kind:
            return
        item["kind"] = kind
        if kind == "widget":
            item["widget"] = core.normalize_widget_cfg(item.get("widget"), fallback_type="clock")
            self._key_widget_sigs.pop(self.selected_key, None)
            self._request_side_poll()
        elif kind == "none":
            item.pop("widget", None)
            self._key_widget_sigs.pop(self.selected_key, None)
            if core.is_bundled_icon(item.get("icon", "")):
                item["icon"] = ""
        else:
            item.pop("widget", None)
            self._key_widget_sigs.pop(self.selected_key, None)
            if core.is_bundled_icon(item.get("icon", "")):
                default_icon = core.get_default_icon_for_kind(kind)
                if default_icon:
                    item["icon"] = default_icon
        core.save_profile(self.data)
        self._refresh_properties()
        self._refresh_keys()
        self._refresh_side_widgets(force=True, upload=False)
        self._schedule_upload()
        if kind == "widget":
            self._open_widget_dialog("key", self.selected_key)
        elif kind == "sequence":
            self._open_flow_dialog()
        elif kind in ("scene", "back_scene", "folder"):
            self.scene_target_row.grab_focus()
        elif kind in ("app", "command", "url", "hotkey", "text", "page_go"):
            self.value_entry.grab_focus()

    def _choose_icon(self):
        def apply_icon(path):
            self.keys[str(self.selected_key)]["icon"] = path
            core.save_profile(self.data)
            self._refresh_keys()
            self._refresh_properties()
            self._schedule_upload()
            self._toast(f"Icono asignado a tecla {self.selected_key}")

        self._open_file_dialog(
            "Seleccionar icono",
            apply_icon,
            filter_name="Imágenes (PNG, JPG, WebP, GIF, BMP)",
            patterns=["*.png", "*.PNG", "*.jpg", "*.JPG", "*.jpeg", "*.JPEG", "*.webp", "*.WEBP", "*.gif", "*.GIF", "*.bmp", "*.BMP"],
            initial_dir=ASSET_DIR,
        )

    def _clear_icon(self):
        self.keys[str(self.selected_key)]["icon"] = ""
        core.save_profile(self.data)
        self._refresh_keys()
        self._refresh_side_widgets(force=True, upload=False)
        self._refresh_properties()
        self._schedule_upload()
        self._toast(f"Icono eliminado de tecla {self.selected_key}")

    def _copy_key(self):
        self._clipboard_key = json.loads(json.dumps(self.keys[str(self.selected_key)]))
        self.paste_button.set_sensitive(True)
        self._toast(f"Tecla {self.selected_key} copiada")

    def _paste_key(self):
        if self._clipboard_key is not None:
            self.keys[str(self.selected_key)] = json.loads(json.dumps(self._clipboard_key))
            core.save_profile(self.data)
            self._refresh_keys()
            self._refresh_properties()
            self._schedule_upload()
            self._toast(f"Pegado en tecla {self.selected_key}")

    def _delete_key(self):
        self.keys[str(self.selected_key)] = core.key_default(self.selected_key)
        core.save_profile(self.data)
        self._refresh_all()
        self._toast(f"Tecla {self.selected_key} limpiada")

    # ------------------------------------------------------------------
    # scene & page operations
    # ------------------------------------------------------------------
    def _add_scene(self):
        self._prompt("Nueva escena", "Nombre de la escena", "", "Crear", self._do_add_scene)

    def _do_add_scene(self, name):
        name = name.strip()
        if not name:
            return
        if name in self.data["scenes"]:
            self._show_info("Escena existente", "Ya hay una escena con ese nombre.")
            return
        self.data["scenes"][name] = core.blank_scene(name)
        self.data["selected_scene"] = name
        core.save_profile(self.data)
        self._refresh_all()
        self._toast(f"Escena «{name}» creada")

    def _duplicate_scene(self):
        self._prompt(
            "Duplicar escena",
            "Nombre de la copia",
            f"{self.data['selected_scene']} (copia)",
            "Duplicar",
            self._do_duplicate_scene,
        )

    def _do_duplicate_scene(self, name):
        name = name.strip()
        if not name:
            return
        if name in self.data["scenes"]:
            self._show_info("Escena existente", "Ya hay una escena con ese nombre.")
            return
        clone = json.loads(json.dumps(self.scene))
        clone["name"] = name
        self.data["scenes"][name] = clone
        self.data["selected_scene"] = name
        core.save_profile(self.data)
        self._refresh_all()
        self._toast(f"Escena «{name}» duplicada")

    def _rename_scene(self):
        old = self.data["selected_scene"]
        self._prompt("Renombrar escena", "Nuevo nombre", old, "Renombrar",
                     lambda name: self._do_rename_scene(old, name))

    def _do_rename_scene(self, old, name):
        name = name.strip()
        if not name or name == old:
            return
        if name in self.data["scenes"]:
            self._show_info("Escena existente", "Ya hay una escena con ese nombre.")
            return
        scene = self.data["scenes"].pop(old)
        scene["name"] = name
        self.data["scenes"][name] = scene
        self.data["selected_scene"] = name
        core.save_profile(self.data)
        self._refresh_all()
        self._toast("Escena renombrada")

    def _delete_scene(self):
        if len(self.data["scenes"]) < 2:
            self._show_info("Escena principal", "Debe quedar al menos una escena.")
            return
        name = self.data["selected_scene"]
        self._confirm(
            "Eliminar escena",
            f"Se eliminará «{name}» junto con todas sus páginas y teclas.",
            self._do_delete_scene,
            ok_text="Eliminar",
            destructive=True,
        )

    def _do_delete_scene(self):
        name = self.data["selected_scene"]
        del self.data["scenes"][name]
        self.data["selected_scene"] = next(iter(self.data["scenes"]))
        core.save_profile(self.data)
        self._refresh_all()
        self._toast(f"Escena «{name}» eliminada")

    def _add_page(self):
        n = len(self.scene["pages"]) + 1
        self.scene["pages"].append(
            {"name": f"Página {n}", "keys": {str(i): core.key_default(i) for i in range(1, KEYS + 1)}}
        )
        self._goto_page(len(self.scene["pages"]) - 1)
        self._toast(f"Página {n} añadida")

    def _rename_page(self):
        page = self.page
        current = page["name"]
        if current.startswith("Page "):
            current = f"Página {current[5:]}"
        self._prompt("Renombrar página", "Nombre de la página", current, "Renombrar", self._do_rename_page)

    def _do_rename_page(self, name):
        name = name.strip()
        if not name:
            return
        self.page["name"] = name
        core.save_profile(self.data)
        self._refresh_all()
        self._toast("Página renombrada")

    def _delete_page(self):
        if len(self.scene["pages"]) < 2:
            self._show_info("Página principal", "Cada escena debe tener al menos una página.")
            return
        name = self.page.get("name") or f"Página {self.scene['page'] + 1}"
        if name.startswith("Page "):
            name = f"Página {name[5:]}"
        self._confirm(
            "Eliminar página",
            f"Se eliminará «{name}» y sus {KEYS} teclas.",
            self._do_delete_page,
            ok_text="Eliminar",
            destructive=True,
        )

    def _do_delete_page(self):
        pages = self.scene["pages"]
        if len(pages) < 2:
            return
        idx = max(0, min(self.scene["page"], len(pages) - 1))
        pages.pop(idx)
        self.scene["page"] = max(0, min(idx, len(pages) - 1))
        core.save_profile(self.data)
        self._refresh_all()
        self._toast("Página eliminada")

    def _goto_page(self, n):
        self._last_activity_ts = time.monotonic()
        scene = self.scene
        prev = scene["page"]
        target = max(0, min(n, len(scene["pages"]) - 1))
        scene["page"] = target
        core.save_profile(self.data)
        self._refresh_all()
        if target != prev:
            self._animate_deck("next" if target > prev else "prev")

    def _change_page(self, delta):
        num_pages = len(self.scene["pages"])
        if num_pages <= 1:
            return
        self._goto_page((self.scene["page"] + delta) % num_pages)

    def _save_scene_link(self):
        proc = self.link_entry.get_text().strip()
        self.scene["linked_app"] = proc
        core.save_profile(self.data)
        self.link_expander.set_subtitle(tr("Vinculada a: {proc}", proc=proc) if proc else tr("Sin vincular"))
        self._refresh_scenes_panel()
        self._toast(tr("Vínculo guardado") if proc else tr("Vínculo eliminado"))

    # ------------------------------------------------------------------
    # export / import / reset (Linux JSON + StreamDock .SDProfile)
    # ------------------------------------------------------------------
    def _export_scene(self):
        def do_export(path):
            try:
                fmt = core.export_scene(self.scene, path, all_scenes=self.data["scenes"])
                if fmt == "sdprofile":
                    self._toast("Escena exportada como .SDProfile (compatible con Windows/macOS)")
                else:
                    self._toast("Escena exportada (.json)")
            except Exception as exc:
                self._show_info("No se pudo exportar", str(exc))

        safe_name = "".join(c if c.isalnum() or c in "-_ " else "_" for c in self.data["selected_scene"]).strip() or "escena"
        self._save_file_dialog(
            tr("Exportar escena"),
            do_export,
            initial_name=f"{safe_name}.json",
            filter_specs=[
                (tr("Escena MiraBox (.json)"), ["*.json", "*.JSON"]),
                (tr("Perfil StreamDock (.SDProfile)"), ["*.SDProfile", "*.sdprofile"]),
            ],
        )

    def _import_scene(self):
        def do_import(path):
            try:
                name, scenes_dict, stats = core.import_scene_file(path, existing_scenes=self.data["scenes"])
                for sname, sdata in scenes_dict.items():
                    self.data["scenes"][sname] = sdata
                self.data["selected_scene"] = name
                core.save_profile(self.data)
                self._refresh_all()
                summary = f"Escena «{name}» importada ({stats['pages']} pág., {stats['keys_imported']} teclas"
                if stats["folders"]:
                    summary += f", {stats['folders']} carpetas"
                summary += ")"
                self._toast(summary)
                if stats["warnings"]:
                    uniq = list(dict.fromkeys(stats["warnings"]))
                    preview = "\n".join(f"• {w}" for w in uniq[:12])
                    if len(uniq) > 12:
                        preview += f"\n… (+{len(uniq) - 12} más)"
                    self._show_info(
                        "Acciones de Windows para revisar",
                        f"Se importó «{name}» con sus iconos y páginas.\n"
                        f"Algunas acciones eran específicas de Windows o plugins externos y quedaron listas para reasignar:\n\n{preview}",
                    )
            except Exception as exc:
                self._show_info("No se pudo importar", str(exc))

        self._open_file_dialog(
            tr("Importar escena (Linux / Windows)"),
            do_import,
            filter_specs=[
                (tr("Escenas compatibles (.json, .SDProfile)"), ["*.json", "*.JSON", "*.SDProfile", "*.sdprofile", "*.streamDeckProfile"]),
                (tr("Perfil StreamDock (.SDProfile)"), ["*.SDProfile", "*.sdprofile", "*.streamDeckProfile"]),
                (tr("Escena MiraBox (.json)"), ["*.json", "*.JSON"]),
            ],
        )

    def _reset_scene(self):
        name = self.data["selected_scene"]
        self._confirm(
            "Restablecer escena",
            f"Se borrarán todas las páginas y teclas de «{name}».",
            self._do_reset_scene,
            ok_text="Restablecer",
            destructive=True,
        )

    def _do_reset_scene(self):
        name = self.data["selected_scene"]
        old = self.scene
        fresh = core.blank_scene(name)
        fresh["linked_app"] = old.get("linked_app", "")
        fresh["parent"] = old.get("parent", "")
        self.data["scenes"][name] = fresh
        core.save_profile(self.data)
        self._refresh_all()
        self._toast("Escena restablecida")

    def _reset_all(self):
        self._confirm(
            "Restablecer todo",
            "Se borrarán todas las escenas, páginas y ajustes guardados.",
            self._do_reset_all,
            ok_text="Restablecer todo",
            destructive=True,
        )

    def _do_reset_all(self):
        self.data = core.defaults()
        self._set_autostart(False)
        core.save_profile(self.data)
        self._refresh_all()
        self._toast("Configuración restablecida")

    def _open_profile(self):
        core.CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        subprocess.Popen(["xdg-open", str(core.CONFIG_DIR)])

    def _set_autostart(self, enabled):
        path = Path.home() / ".config" / "autostart" / "mirabox-control.desktop"
        if enabled:
            path.parent.mkdir(parents=True, exist_ok=True)
            parent = Path(__file__).resolve().parent
            command = shutil.which("mirabox-control") or f'"{sys.executable}" "{parent}/app.py"'
            path.write_text(
                "[Desktop Entry]\nType=Application\nName=MiraBox Control\nExec=" + command + "\nX-GNOME-Autostart-enabled=true\n",
                encoding="utf-8",
            )
        else:
            try:
                path.unlink(missing_ok=True)
            except Exception:
                pass

    # ------------------------------------------------------------------
    # preferences dialog (Adw.PreferencesDialog — instant apply)
    # ------------------------------------------------------------------
    def _open_settings(self):
        settings = self.data["settings"]
        dialog = Adw.PreferencesDialog()
        dialog.set_title("Ajustes")
        dialog.set_content_width(600)
        dialog.set_content_height(640)

        page = Adw.PreferencesPage()
        dialog.add(page)

        # Group 1: General
        g_general = Adw.PreferencesGroup(title=tr("General"))

        lang_row = Adw.ComboRow(
            title=tr("Idioma"),
            subtitle=tr("Reinicia la aplicación para aplicar el nuevo idioma"),
        )
        lang_labels = [tr(lbl) for _code, lbl in i18n.SUPPORTED_LANGUAGES]
        lang_codes = [code for code, _lbl in i18n.SUPPORTED_LANGUAGES]
        lang_row.set_model(Gtk.StringList.new(lang_labels))
        cur_lang = str(settings.get("language", "auto") or "auto")
        lang_row.set_selected(lang_codes.index(cur_lang) if cur_lang in lang_codes else 0)

        def on_lang_changed(row, _p):
            idx = row.get_selected()
            if 0 <= idx < len(lang_codes):
                new_code = lang_codes[idx]
                if self.data["settings"].get("language", "auto") != new_code:
                    self.data["settings"]["language"] = new_code
                    i18n.set_language(new_code)
                    core.save_profile(self.data)
                    self._confirm(
                        tr("Idioma actualizado"),
                        tr("El nuevo idioma se aplicará al reiniciar MiraBox Control. ¿Reiniciar ahora?"),
                        self._relaunch_app,
                        ok_text=tr("Reiniciar ahora"),
                    )

        lang_row.connect("notify::selected", on_lang_changed)
        g_general.add(lang_row)

        sw_login = Adw.SwitchRow(
            title=tr("Iniciar al entrar en Ubuntu"),
            subtitle=tr("Abre la aplicación automáticamente al iniciar sesión"),
        )
        sw_login.set_active(bool(settings.get("start_on_login", False)))

        def on_login_changed(row, _p):
            enabled = row.get_active()
            self.data["settings"]["start_on_login"] = enabled
            self._set_autostart(enabled)
            core.save_profile(self.data)

        sw_login.connect("notify::active", on_login_changed)
        g_general.add(sw_login)

        sw_min = Adw.SwitchRow(
            title=tr("Iniciar minimizada"),
            subtitle=tr("Mantiene la ventana oculta en segundo plano al abrir"),
        )
        sw_min.set_active(bool(settings.get("start_minimized", False)))

        def on_min_changed(row, _p):
            self.data["settings"]["start_minimized"] = row.get_active()
            core.save_profile(self.data)

        sw_min.connect("notify::active", on_min_changed)
        g_general.add(sw_min)

        sw_tray = Adw.SwitchRow(
            title=tr("Minimizar a la bandeja al cerrar"),
            subtitle=tr("Sigue activo en segundo plano al cerrar la ventana; usa «Salir» en la bandeja o menú para cerrar por completo"),
        )
        sw_tray.set_active(bool(settings.get("minimize_to_tray", True)))

        def on_tray_changed(row, _p):
            self.data["settings"]["minimize_to_tray"] = row.get_active()
            core.save_profile(self.data)

        sw_tray.connect("notify::active", on_tray_changed)
        g_general.add(sw_tray)

        sw_splash = Adw.SwitchRow(
            title=tr("Animación al iniciar"),
            subtitle=tr("Muestra la animación del logo y título al abrir la aplicación"),
        )
        sw_splash.set_active(bool(settings.get("show_splash_animation", True)))

        def on_splash_changed(row, _p):
            self.data["settings"]["show_splash_animation"] = row.get_active()
            core.save_profile(self.data)

        sw_splash.connect("notify::active", on_splash_changed)
        g_general.add(sw_splash)
        page.add(g_general)

        # Group 2: Dispositivo
        g_dev = Adw.PreferencesGroup(
            title=tr("Dispositivo"),
            description=tr("El HSV293S no dispone de pantalla táctil; el SDK no soporta actualización de firmware."),
        )
        if self.device:
            fw = getattr(self.device, "firmware_version", None) or "—"
            sn = getattr(self.device, "serial_number", None) or "—"
            dev_sub = f"{DEVICE_SUBTITLE} · Firmware {fw} · Serie {sn}"
        else:
            dev_sub = f"{DEVICE_SUBTITLE} · {tr('No conectado')}"
        dev_row = Adw.ActionRow(title=DEVICE_LABEL, subtitle=dev_sub)
        dev_row.add_prefix(Gtk.Image.new_from_icon_name("input-gaming-symbolic"))
        g_dev.add(dev_row)

        bright_row = Adw.ActionRow(title=tr("Brillo LCD"))
        current_bright = int(settings.get("brightness", 80))
        bright_lbl = _label(f"{current_bright}%", cls="numeric dim-label")
        bright_lbl.set_valign(Gtk.Align.CENTER)
        bright_lbl.set_size_request(42, -1)

        bright_adj = Gtk.Adjustment.new(float(current_bright), 0, 100, 5, 10, 0)
        bright_scale = Gtk.Scale(orientation=Gtk.Orientation.HORIZONTAL, adjustment=bright_adj)
        bright_scale.set_digits(0)
        bright_scale.set_draw_value(False)
        bright_scale.set_size_request(180, -1)
        bright_scale.set_valign(Gtk.Align.CENTER)

        def on_bright_changed(scale):
            val = int(round(scale.get_value()))
            bright_lbl.set_text(f"{val}%")
            self.set_brightness(val)

        bright_scale.connect("value-changed", on_bright_changed)
        bright_row.add_suffix(bright_scale)
        bright_row.add_suffix(bright_lbl)
        g_dev.add(bright_row)

        logo_row = Adw.ActionRow(
            title=tr("Logo de arranque"),
            subtitle=tr("Imagen fija guardada en la memoria interna del dispositivo"),
        )
        logo_btn = Gtk.Button(label=tr("Cambiar…"))
        logo_btn.set_valign(Gtk.Align.CENTER)
        logo_btn.connect("clicked", lambda *_a: self._change_boot_logo())
        logo_row.add_suffix(logo_btn)
        g_dev.add(logo_row)

        sw_boot_close = Adw.SwitchRow(
            title=tr("Mostrar fondo de arranque al cerrar"),
            subtitle=tr("Limpia las teclas y deja el logo de arranque visible al salir de la app"),
        )
        sw_boot_close.set_active(bool(settings.get("show_boot_logo_on_close", True)))

        def on_boot_close_changed(row, _p):
            self.data["settings"]["show_boot_logo_on_close"] = row.get_active()
            core.save_profile(self.data)

        sw_boot_close.connect("notify::active", on_boot_close_changed)
        g_dev.add(sw_boot_close)

        sleep_row = Adw.ActionRow(
            title=tr("Modo reposo"),
            subtitle=tr("Apaga la luz LCD; pulsa cualquier tecla física para encender"),
        )
        sleep_btn = Gtk.Button(label=tr("Apagar luz"))
        sleep_btn.set_valign(Gtk.Align.CENTER)
        sleep_btn.connect("clicked", lambda *_a: self.sleep_device())
        sleep_row.add_suffix(sleep_btn)
        g_dev.add(sleep_row)

        cur_timeout = max(0, int(settings.get("sleep_timeout_seconds", 0) or 0))
        init_is_min = (cur_timeout > 0 and cur_timeout % 60 == 0)
        init_val = (cur_timeout // 60) if init_is_min else cur_timeout

        def _timeout_subtitle(secs):
            if secs <= 0:
                return tr("Desactivado (solo manual)")
            return tr("Se apaga tras {t} sin actividad", t=core.format_sleep_duration(secs))

        timer_row = Adw.ActionRow(
            title=tr("Temporizador de reposo"),
            subtitle=_timeout_subtitle(cur_timeout),
        )
        timer_controls = _box(horizontal=True, spacing=6)
        timer_controls.set_valign(Gtk.Align.CENTER)

        timer_adj = Gtk.Adjustment.new(float(init_val), 0, 999, 1, 10, 0)
        timer_spin = Gtk.SpinButton(adjustment=timer_adj, climb_rate=1.0, digits=0)
        timer_spin.set_width_chars(3)
        timer_spin.set_valign(Gtk.Align.CENTER)

        timer_unit = Gtk.DropDown.new_from_strings([tr("Seg"), tr("Min")])
        timer_unit.set_selected(1 if init_is_min else 0)
        timer_unit.set_valign(Gtk.Align.CENTER)

        def on_timer_changed(*_a):
            val = max(0, int(timer_spin.get_value()))
            mult = 60 if timer_unit.get_selected() == 1 else 1
            secs = min(86400, val * mult)
            self.data["settings"]["sleep_timeout_seconds"] = secs
            self._last_activity_ts = time.monotonic()
            timer_row.set_subtitle(_timeout_subtitle(secs))
            core.save_profile(self.data)

        timer_spin.connect("value-changed", on_timer_changed)
        timer_unit.connect("notify::selected", on_timer_changed)
        timer_controls.append(timer_spin)
        timer_controls.append(timer_unit)
        timer_row.add_suffix(timer_controls)
        g_dev.add(timer_row)
        side_row = Adw.ActionRow(
            title=tr("Widgets laterales"),
            subtitle=tr("Configura los 3 slots de la pantalla secundaria"),
        )
        side_cfg_btn = Gtk.Button(label=tr("Configurar…"))
        side_cfg_btn.set_valign(Gtk.Align.CENTER)
        side_cfg_btn.connect("clicked", lambda *_a: (dialog.close(), self._open_widget_dialog("side", 1)))
        side_row.add_suffix(side_cfg_btn)
        g_dev.add(side_row)
        page.add(g_dev)

        # Group 3: Apariencia de teclas
        g_style = Adw.PreferencesGroup(title=tr("Apariencia de teclas"))
        sw_titles = Adw.SwitchRow(
            title=tr("Mostrar títulos sobre iconos"),
            subtitle=tr("Añade una franja legible con el nombre de cada tecla"),
        )
        sw_titles.set_active(bool(settings.get("show_titles", True)))

        def on_titles_changed(row, _p):
            self.data["settings"]["show_titles"] = row.get_active()
            core.save_profile(self.data)
            self._refresh_keys()
            self._schedule_upload()

        sw_titles.connect("notify::active", on_titles_changed)
        g_style.add(sw_titles)

        pos_row = Adw.ComboRow(title=tr("Posición del título"))
        pos_row.set_model(Gtk.StringList.new([tr(lbl) for lbl, _val in TITLE_POSITIONS]))
        pos_row.set_selected(0 if settings.get("title_position", "Bottom") == "Top" else 1)

        def on_pos_changed(row, _p):
            idx = row.get_selected()
            if 0 <= idx < len(TITLE_POSITIONS):
                self.data["settings"]["title_position"] = TITLE_POSITIONS[idx][1]
                core.save_profile(self.data)
                self._refresh_keys()
                self._schedule_upload()

        pos_row.connect("notify::selected", on_pos_changed)
        g_style.add(pos_row)

        font_row = Adw.SpinRow.new_with_range(8, 18, 1)
        font_row.set_title(tr("Tamaño de fuente"))
        font_row.set_subtitle(tr("Entre 8 y 18 puntos"))
        font_row.set_value(float(settings.get("font_size", 11)))

        def on_font_changed(row, _p):
            val = max(8, min(18, int(row.get_value())))
            if self.data["settings"].get("font_size") != val:
                self.data["settings"]["font_size"] = val
                core.save_profile(self.data)
                self._refresh_keys()
                self._schedule_upload()

        font_row.connect("notify::value", on_font_changed)
        g_style.add(font_row)

        bg_path = str(settings.get("background_image", "") or "").strip()
        bg_row = Adw.ActionRow(
            title=tr("Fondo general de teclas"),
            subtitle=Path(bg_path).name if bg_path and Path(bg_path).is_file() else tr("Ninguno (colores por icono)"),
        )
        bg_btns = _box(horizontal=True, spacing=6)
        bg_btns.set_valign(Gtk.Align.CENTER)
        bg_clear_btn = _icon_button("edit-clear-symbolic", tr("Quitar fondo"), lambda: None)
        bg_clear_btn.set_visible(bool(bg_path and Path(bg_path).is_file()))

        def clear_bg():
            self.data["settings"]["background_image"] = ""
            core.save_profile(self.data)
            bg_row.set_subtitle(tr("Ninguno (colores por icono)"))
            bg_clear_btn.set_visible(False)
            self._refresh_keys()
            self._schedule_upload()
            self._toast(tr("Fondo general quitado"))

        def choose_bg():
            def apply_bg(path):
                self.data["settings"]["background_image"] = path
                core.save_profile(self.data)
                bg_row.set_subtitle(Path(path).name)
                bg_clear_btn.set_visible(True)
                self._refresh_keys()
                self._schedule_upload()
                self._toast(tr("Fondo general aplicado en las 15 teclas"))

            self._open_file_dialog(
                tr("Seleccionar fondo general (5×3)"),
                apply_bg,
                filter_name=tr("Imágenes (PNG, JPG, WebP, BMP)"),
                patterns=["*.png", "*.PNG", "*.jpg", "*.JPG", "*.jpeg", "*.JPEG", "*.webp", "*.WEBP", "*.bmp", "*.BMP"],
            )

        bg_clear_btn.connect("clicked", lambda *_a: clear_bg())
        bg_pick_btn = Gtk.Button(label=tr("Elegir…"))
        bg_pick_btn.connect("clicked", lambda *_a: choose_bg())
        bg_btns.append(bg_clear_btn)
        bg_btns.append(bg_pick_btn)
        bg_row.add_suffix(bg_btns)
        g_style.add(bg_row)
        page.add(g_style)

        # Group 4: Datos y actualizaciones
        g_data = Adw.PreferencesGroup(title=tr("Datos y actualizaciones"))
        sw_upd = Adw.SwitchRow(
            title=tr("Buscar actualizaciones automáticamente"),
            subtitle=tr("Comprueba nuevas versiones al iniciar y cada 6 horas"),
        )
        sw_upd.set_active(bool(settings.get("auto_check_updates", True)))

        def on_upd_changed(row, _p):
            self.data["settings"]["auto_check_updates"] = row.get_active()
            core.save_profile(self.data)

        sw_upd.connect("notify::active", on_upd_changed)
        g_data.add(sw_upd)

        mode_label = tr("Código fuente (Git)") if core.is_git_checkout() else tr("Paquete .deb (GitHub Releases)")
        ver_row = Adw.ActionRow(
            title=tr("Versión instalada: v{v}", v=core.get_app_version()),
            subtitle=mode_label,
        )
        ver_btns = _box(horizontal=True, spacing=6)
        ver_btns.set_valign(Gtk.Align.CENTER)
        check_btn = Gtk.Button(label=tr("Buscar ahora"))
        check_btn.connect("clicked", lambda *_a: self._start_update_check(manual=True))
        rel_btn = Gtk.Button(label="Releases")
        rel_btn.add_css_class("flat")
        rel_btn.connect("clicked", lambda *_a: webbrowser.open(core.RELEASES_URL))
        ver_btns.append(rel_btn)
        ver_btns.append(check_btn)
        ver_row.add_suffix(ver_btns)
        g_data.add(ver_row)

        cfg_row = Adw.ActionRow(
            title=tr("Carpeta de configuración"),
            subtitle=str(core.CONFIG_DIR),
        )
        open_cfg = Gtk.Button(label=tr("Abrir"))
        open_cfg.set_valign(Gtk.Align.CENTER)
        open_cfg.connect("clicked", lambda *_a: self._open_profile())
        cfg_row.add_suffix(open_cfg)
        g_data.add(cfg_row)

        reset_row = Adw.ActionRow(
            title=tr("Restablecer datos"),
            subtitle=tr("Reinicia la escena actual o borra toda la configuración"),
        )
        reset_btns = _box(horizontal=True, spacing=6)
        reset_btns.set_valign(Gtk.Align.CENTER)
        r_scene = Gtk.Button(label=tr("Escena actual"))
        r_scene.connect("clicked", lambda *_a: self._reset_scene())
        r_all = Gtk.Button(label=tr("Todo"))
        r_all.add_css_class("destructive-action")
        r_all.connect("clicked", lambda *_a: self._reset_all())
        reset_btns.append(r_scene)
        reset_btns.append(r_all)
        reset_row.add_suffix(reset_btns)
        g_data.add(reset_row)
        page.add(g_data)

        dialog.present(self.win)

    def _change_boot_logo(self):
        if not self.device:
            self._show_info("Dispositivo desconectado", "Conecta el MiraBox antes de cambiar el logo.")
            return

        def on_pick(path):
            self._confirm(
                "Escribir logo en el MiraBox",
                "El logo se guarda en la memoria del dispositivo. Usa una imagen fija. ¿Continuar?",
                lambda: self._write_boot_logo(path),
                ok_text="Escribir logo",
            )

        self._open_file_dialog(
            "Seleccionar logo de arranque",
            on_pick,
            filter_name="Imágenes (PNG, JPG, WebP, BMP)",
            patterns=["*.png", "*.PNG", "*.jpg", "*.JPG", "*.jpeg", "*.JPEG", "*.webp", "*.WEBP", "*.bmp", "*.BMP"],
        )

    def _write_boot_logo(self, path):
        if not self.device:
            self._show_info("Dispositivo desconectado", "Conecta el MiraBox antes de cambiar el logo.")
            return
        try:
            if core.boot_logo(self.device, path):
                self._toast("Logo de arranque actualizado")
            else:
                self._show_info("No se pudo actualizar", "El dispositivo no confirmó el logo.")
        except Exception as exc:
            self._show_info("No se pudo actualizar", str(exc))

    # ------------------------------------------------------------------
    # presets dialog (Adw.Dialog)
    # ------------------------------------------------------------------
    def _open_tutorial_dialog(self, initial_id="sequence"):
        dialog = Adw.Dialog()
        dialog.set_title(tr("Manual y tutoriales"))
        dialog.set_content_width(1060)
        dialog.set_content_height(740)

        tv = Adw.ToolbarView()
        hb = Adw.HeaderBar()
        hb.set_show_end_title_buttons(True)
        hb.set_title_widget(Adw.WindowTitle(
            title=tr("Manual y tutoriales"),
            subtitle=tr("Guías interactivas con ejemplos animados"),
        ))
        gh_hdr = Gtk.Button()
        gh_hdr.add_css_class("flat")
        gh_hdr.set_tooltip_text(tr("Ver repositorio en GitHub"))
        gh_hdr.set_child(_github_icon_widget(16))
        gh_hdr.connect("clicked", lambda *_a: webbrowser.open(REPO_URL))
        hb.pack_end(gh_hdr)
        tv.add_top_bar(hb)

        topics = [
            {
                "id": "sequence",
                "title": tr("Secuencia de acciones"),
                "icon": "view-list-symbolic",
                "gif": "sequence.gif",
                "intro": tr("Encadena varias acciones en una sola tecla: abrir programas, esperar un tiempo, pulsar atajos y escribir texto automáticamente."),
                "steps": [
                    (tr("1. Asigna «Secuencia de acciones»"), tr("Arrastra «Secuencia de acciones» desde Acciones → Sistema a cualquier tecla, o elígela en el desplegable Acción del inspector.")),
                    (tr("2. Añade pasos en orden"), tr("Pulsa «Editar pasos…» y combina Abrir app, Comando, URL, Atajo, Texto o Esperar (ms) para dar tiempo a que cargue cada ventana.")),
                    (tr("3. Reordena y prueba"), tr("Usa el botón ▶ de la cabecera del inspector para probar la secuencia completa antes de usarla en el dispositivo físico.")),
                ],
                "example": tr("Ejemplo «Empezar directo»:\napp:obs\ndelay:1500\nhotkey:ctrl+alt+r\ntext:¡Directo iniciado!"),
                "tip": tr("Si una app tarda en abrirse, añade siempre un paso «Esperar» (1000–2500 ms) antes del atajo o texto."),
                "cta": (tr("Crear secuencia en la tecla seleccionada"), lambda: (dialog.close(), self._assign_function("Sistema", "Secuencia de acciones", "sequence"))),
            },
            {
                "id": "widgets",
                "title": tr("Widgets y alertas"),
                "icon": "preferences-system-time-symbolic",
                "gif": "widgets.gif",
                "intro": tr("Muestra información en vivo (reloj, CPU, RAM, temperatura, batería de periféricos Bluetooth/USB, clima, micrófono, Docker, red/VPN o comando propio) tanto en la barra lateral como en cualquier tecla."),
                "steps": [
                    (tr("1. Arrastra desde Acciones → Widgets"), tr("Suelta un widget sobre una tecla (1–15) o en uno de los 3 slots de la barra lateral (16–18).")),
                    (tr("2. Mueve o intercambia libremente"), tr("Arrastra widgets entre teclas, dentro de la barra lateral o entre teclas y barra lateral.")),
                    (tr("3. Configura alertas y desencadenantes"), tr("Haz clic en el slot (o en «Configurar widget…») para activar semáforo, parpadeo carmesí, notificación, despertar del reposo o comando.")),
                ],
                "example": tr("Alertas recomendadas:\n  • Temperatura ≥ 80°C → Parpadeo + notificación\n  • Batería periférico ≤ 20% → Semáforo + alerta\n  • Micrófono silenciado → Rojo constante"),
                "tip": tr("Las alertas usan histéresis: notifican y despiertan el MiraBox una sola vez al cruzar el umbral y se rearman al recuperarse."),
                "cta": (tr("Ver Widgets en Acciones"), lambda: (dialog.close(), self.category_dropdown.set_selected(CATEGORIES.index("Widgets")) if "Widgets" in CATEGORIES else None)),
            },
            {
                "id": "scenes",
                "title": tr("Escenas y páginas"),
                "icon": "view-grid-symbolic",
                "gif": "scenes.gif",
                "intro": tr("Organiza tus teclas por aplicación o tarea con múltiples páginas por escena y navegación en un clic."),
                "steps": [
                    (tr("1. Crea escenas y páginas"), tr("Usa «+» en la barra izquierda para crear escenas y «+» en la cabecera del deck para añadir páginas.")),
                    (tr("2. Usa el desplegable «Escena padre»"), tr("En acciones «Cambiar escena», «Volver atrás» o «Carpeta», elige directamente la escena desde el desplegable (sin escribir).")),
                    (tr("3. Importa o exporta perfiles"), tr("Compatible con copias .json (Linux) y .SDProfile (StreamDock de Windows/macOS).")),
                ],
                "example": tr("Cambio automático:\n  Abre «Cambio automático» abajo a la izquierda y vincula una escena al nombre del proceso (ej. obs, discord)."),
                "tip": tr("En escenas de 1 sola página los botones < y > aparecen desactivados; añade una segunda página para habilitarlos."),
                "cta": None,
            },
            {
                "id": "shortcuts",
                "title": tr("Atajos, texto y reposo"),
                "icon": "input-keyboard-symbolic",
                "gif": "shortcuts.gif",
                "intro": tr("Configura atajos, escritura rápida en Wayland/X11 y ahorro de pantalla automático."),
                "steps": [
                    (tr("1. Permiso de teclado en Wayland"), tr("La primera vez que usas Texto o un Atajo sin D-Bus directo, GNOME pide permiso de escritorio remoto. El token se guarda en portal-token.txt y no vuelve a preguntar.")),
                    (tr("2. Escritura rápida"), tr("El texto se envía en pipeline asíncrono D-Bus para escribir casi al instante sin modificar tu portapapeles.")),
                    (tr("3. Reposo y bandeja del sistema"), tr("En Ajustes → Dispositivo define el temporizador de reposo (seg/min). Al pulsar cualquier tecla física se enciende la pantalla. Al cerrar la ventana sigue en la bandeja.")),
                ],
                "example": tr("Consejo para comandos de terminal:\n  Si quieres lanzar un script o comando bash sin escribirlo, usa la acción «Ejecutar comando / script» en vez de «Texto»."),
                "tip": tr("Pulsa «Salir» en el icono de la bandeja o en el menú principal para cerrar la app por completo y restaurar tu logo de arranque."),
                "cta": None,
            },
            {
                "id": "hardware",
                "title": tr("Hardware y soporte"),
                "icon": "input-gaming-symbolic",
                "gif": None,
                "intro": tr("MiraBox Control detecta automáticamente la familia de 15 teclas del SDK oficial StreamDock y adapta el bisel según el modelo conectado."),
                "steps": [
                    ("MiraBox HSV293S / Stream Dock 293S (5548:6670)", tr("✅ Probado en hardware real · 15 teclas + 3 LCD laterales (80×80).")),
                    ("293sV3 (6603:1014)", tr("🧪 Experimental · 15 teclas + 3 LCD laterales (96×96).")),
                    ("293 / 293V3 / M18", tr("🧪 Experimental · 15 teclas sin barra lateral (el bisel se adapta automáticamente).")),
                ],
                "example": tr("Repositorio: {repo}\nReleases: {releases}", repo=REPO_URL, releases=core.RELEASES_URL),
                "tip": tr("¿Tienes otro modelo o encontraste un fallo? Abre un issue en GitHub indicando tu VID:PID (lsusb)."),
                "cta": (tr("Abrir repositorio en GitHub"), lambda: webbrowser.open(REPO_URL)),
            },
        ]

        active_anim = {"obj": None}

        root_split = _box(horizontal=True, spacing=0)

        nav_list = Gtk.ListBox()
        nav_list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        nav_list.add_css_class("navigation-sidebar")
        nav_list.add_css_class("tutorial-sidebar")
        nav_list.set_size_request(230, -1)

        nav_rows = []
        for t in topics:
            row = Gtk.ListBoxRow()
            rbox = _box(horizontal=True, spacing=10)
            rbox.set_margin_top(9)
            rbox.set_margin_bottom(9)
            rbox.set_margin_start(10)
            rbox.set_margin_end(10)
            ico = Gtk.Image.new_from_icon_name(t["icon"])
            ico.set_pixel_size(16)
            rbox.append(ico)
            lbl = _label(t["title"], xalign=0.0)
            lbl.set_ellipsize(3)
            lbl.set_hexpand(True)
            rbox.append(lbl)
            row.set_child(rbox)
            nav_list.append(row)
            nav_rows.append(row)

        content_scroll = Gtk.ScrolledWindow()
        content_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        content_scroll.set_hexpand(True)
        content_scroll.set_vexpand(True)

        content_box = _box(spacing=14)
        content_box.set_margin_top(18)
        content_box.set_margin_bottom(22)
        content_box.set_margin_start(22)
        content_box.set_margin_end(22)
        content_scroll.set_child(content_box)

        def stop_anim():
            if active_anim["obj"] is not None:
                active_anim["obj"].stop()
                active_anim["obj"] = None

        def reset_scroll():
            vadj = content_scroll.get_vadjustment()
            if vadj is not None:
                vadj.set_value(0.0)
            return False

        def render_topic(topic):
            stop_anim()
            reset_scroll()
            _clear_box(content_box)

            content_box.append(_label(topic["title"], cls="title-2", xalign=0.0))
            intro = _label(topic["intro"], cls="dim-label", xalign=0.0)
            intro.set_wrap(True)
            content_box.append(intro)

            if topic.get("gif"):
                gpath = TUTORIALS_DIR / topic["gif"]
                if gpath.is_file():
                    gif_frame = _box()
                    gif_frame.add_css_class("tutorial-gif-frame")
                    gif_frame.set_halign(Gtk.Align.CENTER)
                    anim = AnimatedGifView(gpath, width=700, height=428)
                    gif_frame.append(anim.picture)
                    content_box.append(gif_frame)
                    anim.start()
                    active_anim["obj"] = anim

                    ctrl_bar = _box(horizontal=True, spacing=8)
                    ctrl_bar.set_halign(Gtk.Align.CENTER)
                    play_btn = Gtk.Button(label=tr("Pausar animación"))
                    play_btn.add_css_class("flat")
                    def on_toggle(*_a, a_ref=anim, b_ref=play_btn):
                        playing = a_ref.toggle()
                        b_ref.set_label(tr("Pausar animación") if playing else tr("Reproducir animación"))
                    play_btn.connect("clicked", on_toggle)
                    ctrl_bar.append(play_btn)
                    content_box.append(ctrl_bar)

            # Steps card
            steps_group = Adw.PreferencesGroup(title=tr("Cómo funciona"))
            for stitle, sdesc in topic["steps"]:
                row = Adw.ActionRow(title=stitle, subtitle=sdesc)
                row.set_subtitle_lines(0)
                steps_group.add(row)
            content_box.append(steps_group)

            # Practical example card
            ex_group = Adw.PreferencesGroup(title=tr("Ejemplo práctico"))
            ex_box = _box(spacing=6)
            ex_box.add_css_class("card")
            ex_box.set_margin_top(2)
            ex_lbl = _label(topic["example"], xalign=0.0)
            ex_lbl.set_wrap(True)
            ex_lbl.set_selectable(True)
            ex_lbl.set_margin_top(12)
            ex_lbl.set_margin_bottom(12)
            ex_lbl.set_margin_start(14)
            ex_lbl.set_margin_end(14)
            ex_lbl.add_css_class("monospace")
            ex_box.append(ex_lbl)
            ex_group.add(ex_box)
            content_box.append(ex_group)

            # Tip row
            tip_lbl = _label(f"💡 {tr('Consejo')}: {topic['tip']}", cls="caption dim-label", xalign=0.0)
            tip_lbl.set_wrap(True)
            content_box.append(tip_lbl)

            if topic.get("cta"):
                cta_lbl, cta_fn = topic["cta"]
                cta_row = _box(horizontal=True, spacing=10)
                cta_btn = Gtk.Button(label=cta_lbl)
                cta_btn.add_css_class("suggested-action")
                cta_btn.add_css_class("pill")
                cta_btn.connect("clicked", lambda *_a: cta_fn())
                cta_row.append(cta_btn)
                if topic["id"] == "hardware":
                    rel_btn = Gtk.Button(label=tr("Ver Releases"))
                    rel_btn.add_css_class("pill")
                    rel_btn.connect("clicked", lambda *_a: webbrowser.open(core.RELEASES_URL))
                    cta_row.append(rel_btn)
                content_box.append(cta_row)
            GLib.idle_add(reset_scroll)

        def on_row_selected(_lb, row):
            if row is None:
                return
            try:
                idx = nav_rows.index(row)
            except ValueError:
                return
            render_topic(topics[idx])

        nav_list.connect("row-selected", on_row_selected)
        dialog.connect("closed", lambda *_a: stop_anim())

        root_split.append(nav_list)
        root_split.append(content_scroll)
        tv.set_content(root_split)
        dialog.set_child(tv)

        start_idx = next((i for i, t in enumerate(topics) if t["id"] == initial_id), 0)
        nav_list.select_row(nav_rows[start_idx])
        dialog.present(self.win)

    def _open_presets(self):
        dialog = Adw.Dialog()
        dialog.set_title(tr("Presets populares"))
        dialog.set_content_width(900)
        dialog.set_content_height(600)

        tv = Adw.ToolbarView()
        hb = Adw.HeaderBar()
        hb.set_show_end_title_buttons(True)
        hb.set_title_widget(Adw.WindowTitle(title=tr("Presets populares"), subtitle=tr("Plantillas listas para 15 teclas")))
        tv.add_top_bar(hb)

        shell = _box(spacing=14)
        shell.set_margin_top(14)
        shell.set_margin_bottom(14)
        shell.set_margin_start(16)
        shell.set_margin_end(16)

        content = _box(horizontal=True, spacing=14)
        content.set_vexpand(True)
        content.set_hexpand(True)

        # Left preset list (.card + .navigation-sidebar)
        left_card = _box()
        left_card.add_css_class("card")
        left_card.set_size_request(290, -1)
        left_card.set_hexpand(False)
        left_hdr = _label(tr("CONFIGURACIONES"), cls="section-kicker", xalign=0.0)
        left_hdr.set_margin_top(12)
        left_hdr.set_margin_start(14)
        left_hdr.set_margin_bottom(6)
        left_card.append(left_hdr)

        preset_list = Gtk.ListBox()
        preset_list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        preset_list.add_css_class("navigation-sidebar")
        preset_scroll = Gtk.ScrolledWindow()
        preset_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        preset_scroll.set_vexpand(True)
        preset_scroll.set_child(preset_list)
        left_card.append(preset_scroll)

        # Right preview panel
        right_card = _box(spacing=10)
        right_card.add_css_class("card")
        right_card.set_hexpand(True)
        right_card.set_vexpand(True)
        right_inner = _box(spacing=10)
        right_inner.set_margin_top(16)
        right_inner.set_margin_bottom(16)
        right_inner.set_margin_start(18)
        right_inner.set_margin_end(18)

        self._preset_title_widget = _label("", cls="title-2", xalign=0.0)
        right_inner.append(self._preset_title_widget)

        self._preset_desc_widget = _label("", cls="dim-label", xalign=0.0)
        self._preset_desc_widget.set_wrap(True)
        right_inner.append(self._preset_desc_widget)

        self._preset_req_widget = _label("", cls="req-chip", xalign=0.0)
        self._preset_req_widget.set_halign(Gtk.Align.START)
        right_inner.append(self._preset_req_widget)

        right_inner.append(_label(tr("VISTA PREVIA · 5 × 3"), cls="section-kicker", xalign=0.0))

        preview = Gtk.Grid()
        preview.set_column_spacing(8)
        preview.set_row_spacing(8)
        preview.set_column_homogeneous(True)
        preview.set_vexpand(True)
        preview.set_valign(Gtk.Align.CENTER)
        right_inner.append(preview)

        self._preset_cells = []
        self._preset_icons = []
        for i in range(1, KEYS + 1):
            cell = _box(spacing=4)
            cell.add_css_class("preview-cell")
            cell.set_size_request(96, 86)

            num = _label(f"{i:02d}", cls="preview-num", xalign=0.0)
            icon = Gtk.Image()
            icon.set_pixel_size(34)
            icon.set_vexpand(True)
            label_widget = _label("", cls="preview-label", xalign=0.5)
            label_widget.set_wrap(True)
            label_widget.set_justify(Gtk.Justification.CENTER)
            label_widget.set_max_width_chars(12)
            cell.append(num)
            cell.append(icon)
            cell.append(label_widget)

            preview.attach(cell, (i - 1) % 5, (i - 1) // 5, 1, 1)
            self._preset_icons.append(icon)
            self._preset_cells.append(label_widget)

        right_card.append(right_inner)
        content.append(left_card)
        content.append(right_card)
        shell.append(content)

        # Action bar
        buttons = _box(horizontal=True, spacing=8)
        cancel_btn = Gtk.Button(label=tr("Cancelar"))
        cancel_btn.connect("clicked", lambda *_a: dialog.close())
        buttons.append(cancel_btn)
        sp = _box(horizontal=True)
        sp.set_hexpand(True)
        buttons.append(sp)
        create_btn = Gtk.Button(label=tr("Crear escena"))
        create_btn.add_css_class("suggested-action")
        create_btn.connect("clicked", lambda *_a: self._apply_preset(self._preset_index, dialog))
        buttons.append(create_btn)
        shell.append(buttons)

        for index, item in enumerate(PRESETS):
            row = Gtk.ListBoxRow()
            content_row = _box(spacing=3)
            content_row.set_margin_top(8)
            content_row.set_margin_bottom(8)
            content_row.set_margin_start(8)
            content_row.set_margin_end(8)
            title_lbl = _label(tr(item["name"]), cls="heading", xalign=0.0)
            title_lbl.set_halign(Gtk.Align.FILL)
            desc = _label(tr(item["description"]), cls="caption dim-label", xalign=0.0)
            desc.set_halign(Gtk.Align.FILL)
            desc.set_wrap(True)
            desc.set_lines(2)
            desc.set_ellipsize(3)
            content_row.append(title_lbl)
            content_row.append(desc)
            row.set_child(content_row)
            preset_list.append(row)

        preset_list.connect("selected-rows-changed", lambda *_a: self._on_preset_selected(preset_list))
        if PRESETS:
            self._select_preset(0, preset_list)

        tv.set_content(shell)
        dialog.set_child(tv)
        dialog.present(self.win)

    def _select_preset(self, index, listbox):
        for i, row in enumerate(self._iter_children(listbox)):
            if i == index:
                listbox.select_row(row)
                break
        self._preset_index = index
        self._refresh_preset_view(index)

    def _iter_children(self, listbox):
        child = listbox.get_first_child()
        while child is not None:
            yield child
            child = child.get_next_sibling()

    def _on_preset_selected(self, listbox):
        selected = listbox.get_selected_row()
        if selected is None:
            return
        for i, row in enumerate(self._iter_children(listbox)):
            if row is selected:
                self._preset_index = i
                self._refresh_preset_view(i)
                break

    def _refresh_preset_view(self, index):
        item = PRESETS[index]
        self._preset_title_widget.set_text(tr(item["name"]))
        self._preset_desc_widget.set_text(tr(item["description"]))
        self._preset_req_widget.set_text(tr("Aplicaciones: {req}", req=tr(item["requirements"])))
        actions = item["actions"]
        for i, cell_label in enumerate(self._preset_cells, start=1):
            action = actions.get(i)
            if action:
                cell_label.set_text(action[0])
                icon_key = PRESET_ICONS.get(action[0].casefold(), "")
                icon_path = ASSET_DIR / f"{icon_key}.png" if icon_key else None
                preview = core.get_preview_icon_path(icon_path) if icon_path and icon_path.is_file() else None
                if preview and preview.is_file():
                    self._preset_icons[i - 1].set_from_file(str(preview))
                    self._preset_icons[i - 1].set_visible(True)
                else:
                    self._preset_icons[i - 1].set_visible(False)
            else:
                cell_label.set_text("—")
                self._preset_icons[i - 1].set_visible(False)

    def _apply_preset(self, index, dialog):
        template = PRESETS[index]
        base = template["name"]
        name = base
        suffix = 2
        while name in self.data["scenes"]:
            name = f"{base} ({suffix})"
            suffix += 1
        scene = core.blank_scene(name)
        for key, (label, kind, value) in template["actions"].items():
            icon_name = PRESET_ICONS.get(label.casefold(), "")
            icon_path = ASSET_DIR / f"{icon_name}.png" if icon_name else None
            scene["pages"][0]["keys"][str(key)] = {
                "label": label,
                "kind": kind,
                "value": value,
                "icon": str(icon_path) if icon_path and icon_path.is_file() else "",
            }
        scene["preset"] = template["name"]
        if template.get("linked_app"):
            scene["linked_app"] = template["linked_app"]
        self.data["scenes"][name] = scene
        self.data["selected_scene"] = name
        core.save_profile(self.data)
        self._refresh_all()
        self._toast(f"Escena «{name}» creada desde preset")
        dialog.close()

    # ------------------------------------------------------------------
    # sequence editor dialog (Adw.Dialog)
    # ------------------------------------------------------------------
    def _open_flow_dialog(self):
        item = self.keys[str(self.selected_key)]
        dialog = Adw.Dialog()
        dialog.set_title(tr("Secuencia de acciones"))
        dialog.set_content_width(580)
        dialog.set_content_height(440)

        tv = Adw.ToolbarView()
        hb = Adw.HeaderBar()
        hb.set_show_end_title_buttons(True)
        hb.set_title_widget(Adw.WindowTitle(title=tr("Secuencia de acciones"), subtitle=tr("Tecla {n}", n=self.selected_key)))
        tv.add_top_bar(hb)

        shell = _box(spacing=10)
        shell.set_margin_top(14)
        shell.set_margin_bottom(14)
        shell.set_margin_start(16)
        shell.set_margin_end(16)

        hint = _label(tr("Una acción por línea. Pulsa un chip para insertar una plantilla:"), cls="caption dim-label", xalign=0.0)
        shell.append(hint)

        buffer = Gtk.TextBuffer()
        buffer.set_text(item.get("value", ""))

        def insert_line(snippet):
            end = buffer.get_end_iter()
            prefix = "\n" if buffer.get_char_count() > 0 and not buffer.get_text(buffer.get_start_iter(), end, False).endswith("\n") else ""
            buffer.insert(end, f"{prefix}{snippet}")

        chips = _box(horizontal=True, spacing=6)
        for lbl, tpl in (
            (tr("+ App"), "app:firefox"),
            (tr("+ Comando"), "cmd:echo Hola"),
            (tr("+ URL"), "url:https://ejemplo.com"),
            (tr("+ Atajo"), "hotkey:ctrl+s"),
            (tr("+ Texto"), "text:Hola"),
            (tr("+ Pausa"), "delay:500"),
        ):
            b = Gtk.Button(label=lbl)
            b.add_css_class("flow-chip")
            b.connect("clicked", lambda *_a, t=tpl: insert_line(t))
            chips.append(b)
        shell.append(chips)

        text_view = Gtk.TextView(buffer=buffer)
        text_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        text_view.set_hexpand(True)
        text_view.set_vexpand(True)

        scroll = Gtk.ScrolledWindow()
        scroll.add_css_class("card")
        scroll.add_css_class("flow-editor")
        scroll.set_vexpand(True)
        scroll.set_child(text_view)
        shell.append(scroll)

        buttons = _box(horizontal=True, spacing=8)
        cancel_btn = Gtk.Button(label=tr("Cancelar"))
        cancel_btn.connect("clicked", lambda *_a: dialog.close())
        buttons.append(cancel_btn)
        sp = _box(horizontal=True)
        sp.set_hexpand(True)
        buttons.append(sp)
        save_btn = Gtk.Button(label=tr("Guardar secuencia"))
        save_btn.add_css_class("suggested-action")
        save_btn.connect("clicked", lambda *_a: self._save_flow(buffer, dialog))
        buttons.append(save_btn)
        shell.append(buttons)

        tv.set_content(shell)
        dialog.set_child(tv)
        dialog.present(self.win)

    def _save_flow(self, buffer, dialog):
        value = buffer.get_text(buffer.get_start_iter(), buffer.get_end_iter(), False)
        self.keys[str(self.selected_key)]["value"] = value
        core.save_profile(self.data)
        self._refresh_properties()
        self._refresh_keys()
        self._schedule_upload()
        self._toast(tr("Secuencia guardada"))
        dialog.close()

    # ------------------------------------------------------------------
    # native Libadwaita 1.5 alert dialogs
    # ------------------------------------------------------------------
    def _show_info(self, title, text):
        dlg = Adw.AlertDialog(heading=tr(title), body=tr(text))
        dlg.add_response("ok", tr("Aceptar"))
        dlg.set_default_response("ok")
        dlg.set_close_response("ok")
        dlg.present(self.win)

    def _confirm(self, title, text, on_ok, ok_text="Confirmar", destructive=False):
        dlg = Adw.AlertDialog(heading=tr(title), body=tr(text))
        dlg.add_response("cancel", tr("Cancelar"))
        dlg.add_response("ok", tr(ok_text))
        appearance = Adw.ResponseAppearance.DESTRUCTIVE if destructive else Adw.ResponseAppearance.SUGGESTED
        dlg.set_response_appearance("ok", appearance)
        dlg.set_default_response("cancel" if destructive else "ok")
        dlg.set_close_response("cancel")

        def on_response(_dialog, response):
            if response == "ok":
                try:
                    on_ok()
                except Exception as exc:
                    logging.exception("Confirm action failed: %s", exc)

        dlg.connect("response", on_response)
        dlg.present(self.win)

    def _prompt(self, title, placeholder, initial, ok_text, on_ok):
        dlg = Adw.AlertDialog(heading=title)
        dlg.add_response("cancel", "Cancelar")
        dlg.add_response("ok", ok_text)
        dlg.set_response_appearance("ok", Adw.ResponseAppearance.SUGGESTED)
        dlg.set_default_response("ok")
        dlg.set_close_response("cancel")

        entry = Gtk.Entry()
        entry.set_placeholder_text(placeholder)
        entry.set_text(initial or "")
        entry.set_activates_default(True)
        dlg.set_extra_child(entry)

        def on_response(_dialog, response):
            if response == "ok":
                value = entry.get_text().strip()
                try:
                    on_ok(value)
                except Exception as exc:
                    logging.exception("Prompt action failed: %s", exc)

        dlg.connect("response", on_response)
        dlg.present(self.win)
        GLib.idle_add(lambda: (entry.grab_focus(), False)[1])

    # ------------------------------------------------------------------
    # library assignment
    # ------------------------------------------------------------------
    def _assign_selected_row(self):
        selected = self.library_list.get_selected_row()
        if selected is None:
            return
        func_tuple = self._row_to_function.get(selected)
        if func_tuple is None:
            return
        self._assign_function(*func_tuple)

    def _assign_function(self, group, label, kind, default_value=None, icon_stem=None, _sym_icon=None):
        if kind == "widget" and default_value:
            self._assign_widget_to_key(self.selected_key, str(default_value))
            return
        item = self.keys[str(self.selected_key)]
        item["kind"] = kind
        if kind == "folder":
            self._prompt(
                "Crear carpeta",
                "Nombre de la carpeta",
                "",
                "Crear",
                lambda name: self._finalize_folder(name, item, label),
            )
            return
        chosen_icon = ""
        if icon_stem:
            p = ASSET_DIR / f"{icon_stem}.png"
            if p.is_file():
                chosen_icon = str(p)
        if not chosen_icon:
            chosen_icon = core.get_default_icon_for_kind(kind)
        if chosen_icon:
            item["icon"] = chosen_icon
        if default_value is not None:
            item["value"] = default_value
            item["label"] = label[:30]
        else:
            current_label = str(item.get("label", "") or "").strip()
            is_generic = (
                not current_label
                or re.fullmatch(r"(Tecla|Key)\s+\d+", current_label) is not None
            )
            if is_generic:
                item["label"] = label[:30]
            if kind == "back_scene":
                item["value"] = self.scene.get("parent", "")
        core.save_profile(self.data)
        self._refresh_properties()
        self._refresh_keys()
        self._schedule_upload()
        self._toast(f"«{label}» asignada a tecla {self.selected_key}")
        if kind == "sequence":
            self._open_flow_dialog()
        elif default_value and ("NOMBRE_CONTENEDOR" in default_value or "Escena 1" in default_value):
            self.value_entry.grab_focus()
        elif default_value is None and kind in ("app", "command", "url", "hotkey", "text", "page_go"):
            self.value_entry.grab_focus()

    def _finalize_folder(self, name, item, label):
        name = name.strip()
        if not name:
            item["kind"] = "none"
            core.save_profile(self.data)
            self._refresh_properties()
            return
        if name in self.data["scenes"]:
            self._show_info("Nombre ocupado", "Ya hay una escena o carpeta con ese nombre.")
            item["kind"] = "none"
            core.save_profile(self.data)
            self._refresh_properties()
            return
        folder = core.blank_scene(name)
        folder["parent"] = self.data["selected_scene"]
        self.data["scenes"][name] = folder
        item["value"] = name
        item["label"] = name[:30]
        default_icon = core.get_default_icon_for_kind("folder")
        if default_icon:
            item["icon"] = default_icon
        core.save_profile(self.data)
        self._refresh_properties()
        self._refresh_keys()
        self._schedule_upload()
        self._toast(f"Carpeta «{name}» asignada a tecla {self.selected_key}")

    # ------------------------------------------------------------------
    # close / shutdown
    # ------------------------------------------------------------------
    def _on_close(self, *_args):
        if (
            not self._quitting
            and self.data["settings"].get("minimize_to_tray", True)
            and self.win is not None
        ):
            self.win.set_visible(False)
            if not self._tray_notified:
                self._tray_notified = True
                try:
                    note = Gio.Notification.new(core.APP_NAME)
                    note.set_body(tr("Ejecutándose en segundo plano en la bandeja"))
                    self.app.send_notification("tray-hint", note)
                except Exception:
                    pass
            return True
        self._cancel_sleep_timer(notify=False)
        if self._idle_sleep_id is not None:
            try:
                GLib.source_remove(self._idle_sleep_id)
            except Exception:
                pass
            self._idle_sleep_id = None
        if self._side_timer_id is not None:
            try:
                GLib.source_remove(self._side_timer_id)
            except Exception:
                pass
            self._side_timer_id = None
        self._side_poll_event.set()
        for tid in list(self._pulse_timers.values()):
            try:
                GLib.source_remove(tid)
            except Exception:
                pass
        self._pulse_timers.clear()
        if self._splash is not None:
            self._splash.finish()
        if self._tray is not None:
            self._tray.stop()
            self._tray = None
        self._close_device(restore_boot=True)
        return False


def main():
    app = Adw.Application(application_id="com.mirabox.control")
    ui = MiraBoxApp(app)
    app.connect("activate", lambda _a: ui.start())
    app.connect("shutdown", lambda _a: ui._on_shutdown())
    return app.run(sys.argv)


if __name__ == "__main__":
    sys.exit(main())
