#!/usr/bin/env python3
"""Lightweight, zero-dependency i18n module for MiraBox Control.

Uses Spanish source strings as keys so existing code and fallback behavior
stay 100% intact when a string is not yet translated. Add new languages by
registering a code in SUPPORTED_LANGUAGES and adding a dict in TRANSLATIONS.
"""
from __future__ import annotations

import locale
import os

SUPPORTED_LANGUAGES = [
    ("auto", "Automático (sistema)"),
    ("es", "Español"),
    ("en", "English"),
]

_CURRENT_SETTING = "auto"
_RESOLVED_LANG = "es"


def detect_system_language() -> str:
    """Detect preferred language code from environment / system locale."""
    for env_key in ("LC_ALL", "LC_MESSAGES", "LANGUAGE", "LANG"):
        val = str(os.environ.get(env_key, "") or "").strip()
        if not val:
            continue
        code = val.split(":")[0].split(".")[0].split("_")[0].split("-")[0].lower()
        if code in ("es", "en"):
            return code
    try:
        loc = locale.getlocale()[0] or ""
        code = loc.split("_")[0].split("-")[0].lower()
        if code in ("es", "en"):
            return code
    except Exception:
        pass
    return "en"


def set_language(setting: str) -> str:
    """Set language setting ('auto', 'es', 'en') and return the resolved code."""
    global _CURRENT_SETTING, _RESOLVED_LANG
    code = str(setting or "auto").strip().lower()
    if code not in ("auto", "es", "en"):
        code = "auto"
    _CURRENT_SETTING = code
    _RESOLVED_LANG = detect_system_language() if code == "auto" else code
    return _RESOLVED_LANG


def get_language_setting() -> str:
    return _CURRENT_SETTING


def get_language() -> str:
    return _RESOLVED_LANG


# Initialize from system locale immediately on import (overridden once profile loads).
set_language("auto")


EN = {
    # Language selector
    "Idioma": "Language",
    "Automático (sistema)": "Automatic (system)",
    "Reinicia la aplicación para aplicar el nuevo idioma": "Restart the app to apply the new language",
    "Idioma actualizado": "Language updated",
    "El nuevo idioma se aplicará al reiniciar MiraBox Control. ¿Reiniciar ahora?": "The new language will apply after restarting MiraBox Control. Restart now?",
    "Reiniciar ahora": "Restart now",
    "Más tarde": "Later",

    # Splash & status
    "Iniciando…": "Starting…",
    "Buscando actualizaciones…": "Checking for updates…",
    "Cargando perfil…": "Loading profile…",
    "Conectando dispositivo…": "Connecting device…",
    "Versión {v} al día": "Version {v} is up to date",
    "Nueva versión disponible: {v}": "New version available: {v}",
    "Listo": "Ready",
    "Buscando…": "Searching…",
    "Conectado": "Connected",
    "Sin conexión": "Disconnected",
    "Desconectado": "Disconnected",
    "Reconectando…": "Reconnecting…",
    "Modo reposo": "Sleep mode",
    "Dispositivo en reposo · toca cualquier tecla física para encender": "Device sleeping · tap any physical key to wake",
    "Dispositivo encendido": "Device awake",
    "{n} teclas · v{v}": "{n} keys · v{v}",

    # Header bar & app menu
    "Menú principal": "Main menu",
    "Ajustes": "Settings",
    "Reconectar dispositivo": "Reconnect device",
    "Presets populares…": "Popular presets…",
    "Abrir MiraBox Space": "Open MiraBox Space",
    "Guía oficial": "Official guide",
    "Buscar actualizaciones": "Check for updates",
    "Abrir carpeta de configuración": "Open config folder",
    "Restablecer escena actual": "Reset current scene",
    "Acerca de MiraBox Control": "About MiraBox Control",

    # Scenes sidebar
    "Escenas": "Scenes",
    "Nueva escena": "New scene",
    "Opciones de escena": "Scene options",
    "Renombrar escena": "Rename scene",
    "Duplicar escena": "Duplicate scene",
    "Importar escena…": "Import scene…",
    "Exportar escena…": "Export scene…",
    "Eliminar escena": "Delete scene",
    "Cambio automático": "Auto-switch",
    "Sin vincular": "Unlinked",
    "Vinculada a: {proc}": "Linked to: {proc}",
    "Proceso de escritorio": "Desktop process",
    "Guardar vínculo": "Save link",
    "Vincular a la app activa": "Link to active app",
    "Guardar": "Save",
    "Vínculo guardado": "Link saved",
    "Vínculo eliminado": "Link removed",
    "Carpeta de «{parent}»": "Folder in “{parent}”",
    "App: {proc}": "App: {proc}",
    "{n} página": "{n} page",
    "{n} páginas": "{n} pages",

    # Center deck & pagination
    "Página {n}": "Page {n}",
    "Página anterior": "Previous page",
    "Página siguiente": "Next page",
    "Añadir página": "Add page",
    "Renombrar página": "Rename page",
    "Eliminar página": "Delete page",
    "Tecla {n}": "Key {n}",
    "Tecla {n} · Vacía": "Key {n} · Empty",
    "Tecla {n} seleccionada": "Key {n} selected",
    "Tecla {n} limpiada": "Key {n} cleared",
    "Tecla {a} movida a tecla {b}": "Key {a} moved to key {b}",
    "Teclas {a} y {b} intercambiadas": "Keys {a} and {b} swapped",
    "Pegado en tecla {n}": "Pasted onto key {n}",
    "Tecla {n} copiada": "Key {n} copied",
    "Ejecutando tecla {n} · {label}…": "Running key {n} · {label}…",
    "Tecla {n} · {label}": "Key {n} · {label}",

    # Inspector
    "Título": "Title",
    "Acción": "Action",
    "Sin acción": "No action",
    "Valor / Destino": "Value / Target",
    "Parámetro (no requerido)": "Parameter (not required)",
    "Icono…": "Icon…",
    "Quitar icono": "Remove icon",
    "Editar pasos…": "Edit steps…",
    "Probar acción de esta tecla": "Test this key's action",
    "Copiar configuración de tecla": "Copy key configuration",
    "Pegar en esta tecla": "Paste onto this key",
    "Limpiar tecla": "Clear key",

    # Actions library sidebar
    "Acciones": "Actions",
    "Buscar acción…": "Search action…",
    "Todas": "All",
    "Navegación": "Navigation",
    "Sistema": "System",
    "Multimedia": "Media",
    "Dispositivo": "Device",
    "Mostrar": "Show",
    "Ocultar": "Hide",
    "Asignar «{label}» a la tecla seleccionada": "Assign “{label}” to selected key",
    "{label} — arrastra a una tecla o pulsa +": "{label} — drag onto a key or press +",

    # FUNCTIONS labels
    "Crear carpeta": "Create folder",
    "Volver atrás": "Go back",
    "Ir a página": "Go to page",
    "Cambiar escena": "Switch scene",
    "Abrir aplicación": "Open application",
    "Ejecutar comando / script": "Run command / script",
    "Abrir sitio web": "Open website",
    "Atajo de teclado": "Keyboard shortcut",
    "Escribir texto": "Type text",
    "Secuencia de acciones": "Action sequence",
    "Reproducir / Pausar": "Play / Pause",
    "Pista siguiente": "Next track",
    "Pista anterior": "Previous track",
    "Subir volumen": "Volume up",
    "Bajar volumen": "Volume down",
    "Silenciar audio": "Mute audio",
    "Silenciar micrófono": "Mute microphone",
    "Subir brillo": "Brightness up",
    "Bajar brillo": "Brightness down",
    "Modo reposo (apagar luz)": "Sleep mode (screen off)",

    # QUICK_ACTIONS labels
    "Contenedores (docker ps)": "Containers (docker ps)",
    "Estadísticas (docker stats)": "Stats (docker stats)",
    "Iniciar contenedor": "Start container",
    "Detener contenedor": "Stop container",
    "Reiniciar contenedor": "Restart container",
    "Logs en vivo": "Live logs",
    "Limpiar sin uso (prune)": "Clean unused (prune)",
    "Abrir OBS Studio": "Open OBS Studio",
    "Iniciar emitiendo": "Launch streaming",
    "Iniciar grabando": "Launch recording",
    "Cámara virtual": "Virtual camera",
    "Alternar emisión (obs-cli)": "Toggle stream (obs-cli)",
    "Alternar grabación (obs-cli)": "Toggle recording (obs-cli)",
    "Pausar grabación (obs-cli)": "Pause recording (obs-cli)",
    "Cambiar escena (obs-cli)": "Switch scene (obs-cli)",
    "Git status (terminal)": "Git status (terminal)",
    "Git pull (escribir)": "Git pull (type)",
    "Git log reciente": "Recent git log",
    "Git diff resumido": "Short git diff",
    "Abrir GitHub": "Open GitHub",
    "Bloquear pantalla": "Lock screen",
    "Captura interactiva": "Interactive screenshot",
    "Vista de actividades": "Activities overview",
    "Monitor del sistema": "System monitor",
    "Alternar tema claro/oscuro": "Toggle light/dark theme",
    "Reiniciar audio (PipeWire)": "Restart audio (PipeWire)",
    "Ver IP y red": "Show IP & network",
    "Suspender equipo": "Suspend computer",

    # VALUE_HINTS
    "Sin parámetro": "No parameter",
    "Comando o app (ej. obs, firefox)": "Command or app (e.g. obs, firefox)",
    "Comando bash o ruta a script.sh": "Bash command or path to script.sh",
    "https://ejemplo.com": "https://example.com",
    "Combinación (ej. ctrl+shift+m)": "Shortcut (e.g. ctrl+shift+m)",
    "Texto que se escribirá": "Text to type",
    "Número de página (ej. 2)": "Page number (e.g. 2)",
    "Nombre de la escena destino": "Target scene name",
    "Nombre de la carpeta": "Folder name",
    "Escena padre": "Parent scene",
    "Temporizador opcional (ej. 30s, 5m, 1m 30s o vacío = ahora)": "Optional timer (e.g. 30s, 5m, 1m 30s or empty = now)",
    "Usa «Editar pasos…» para configurar": "Use “Edit steps…” to configure",
    "Temporizador de reposo": "Sleep timer",
    "Desactivado (solo manual)": "Disabled (manual only)",
    "Se apaga tras {t} sin actividad": "Sleeps after {t} of inactivity",
    "Seg": "Sec",
    "Min": "Min",
    "Reposo en {t} · pulsa de nuevo para cancelar": "Sleeping in {t} · press again to cancel",
    "Temporizador de reposo cancelado": "Sleep timer cancelled",
    "Modo reposo · pulsa cualquier tecla del MiraBox para encender": "Sleep mode · press any MiraBox key to wake",
    "MiraBox encendido": "MiraBox awake",
    "Barra lateral · Slot {n}": "Side bar · Slot {n}",
    "Widget de la barra lateral": "Side bar widget",
    "Pantalla secundaria (solo visual)": "Secondary display (display-only)",
    "Tipo de widget": "Widget type",
    "Etiqueta opcional": "Optional label",
    "Color de acento": "Accent color",
    "Imagen del widget": "Widget image",
    "Widget actualizado": "Widget updated",
    "Reloj": "Clock",
    "Fecha": "Date",
    "CPU": "CPU",
    "RAM": "RAM",
    "Temperatura": "Temperature",
    "Disco": "Disk",
    "Batería": "Battery",
    "Batería periféricos": "Peripheral battery",
    "Tiempo": "Weather",
    "Micrófono / Audio": "Microphone / Audio",
    "Docker": "Docker",
    "Red / VPN": "Network / VPN",
    "Comando": "Command",
    "Escena activa": "Active scene",
    "Imagen": "Image",
    "Vacío (negro)": "Empty (black)",
    "Dispositivo": "Device",
    "Automático (batería más baja)": "Auto (lowest battery)",
    "Ciudad": "City",
    "Actualizar ahora": "Refresh now",
    "Modo": "Mode",
    "Micrófono": "Microphone",
    "Volumen": "Volume",
    "Velocidad ↓ / ↑": "Speed ↓ / ↑",
    "Estado VPN": "VPN status",
    "Intervalo (s)": "Interval (s)",
    "Alertas y desencadenantes": "Alerts & triggers",
    "Activar alerta": "Enable alert",
    "Efecto visual": "Visual effect",
    "Semáforo de color": "Traffic-light color",
    "Parpadeo de alerta": "Alert blink",
    "Semáforo + parpadeo": "Traffic-light + blink",
    "Umbral máximo": "Upper threshold",
    "Umbral mínimo": "Lower threshold",
    "Notificación en escritorio": "Desktop notification",
    "Despertar MiraBox si está en reposo": "Wake MiraBox if sleeping",
    "Comando al dispararse (opcional)": "Command on trigger (optional)",
    "Alerta · MiraBox Control": "Alert · MiraBox Control",
    "Slot {n}: {summary}": "Slot {n}: {summary}",
    "Sin periféricos detectados": "No peripherals detected",
    "Opciones del widget": "Widget options",
    "Esta escena solo tiene 1 página": "This scene only has 1 page",
    "Widgets": "Widgets",
    "WIDGETS": "WIDGETS",
    "Widget": "Widget",
    "Widget en vivo": "Live widget",
    "Configurar widget…": "Configure widget…",
    "Configurar widget y alerta…": "Configure widget & alert…",
    "Widgets laterales": "Side bar widgets",
    "Configura los 3 slots de la pantalla secundaria": "Configure the 3 secondary display slots",
    "Configurar": "Configure",
    "Haz clic para configurar · arrastra para mover": "Click to configure · drag to move",
    "Vacío · clic para añadir widget o arrastra uno aquí": "Empty · click to add a widget or drag one here",
    "{label} — arrastra a una tecla o barra lateral, o pulsa +": "{label} — drag to a key or side bar, or press +",
    "Widget «{label}» asignado a tecla {n}": "Widget “{label}” assigned to key {n}",
    "Widget «{label}» asignado al slot lateral {n}": "Widget “{label}” assigned to side slot {n}",
    "Widgets intercambiados": "Widgets swapped",
    "Widget movido a tecla {n}": "Widget moved to key {n}",
    "Widget movido al slot lateral {n}": "Widget moved to side slot {n}",
    "La barra lateral solo acepta widgets": "The side bar only accepts widgets",
    "Solo puedes intercambiar widgets entre teclas y barra lateral": "You can only swap widgets between keys and the side bar",
    "Actualizando clima…": "Refreshing weather…",
    "Escena destino": "Target scene",
    "Escena padre": "Parent scene",
    "Escena padre (automática)": "Parent scene (automatic)",
    "Automática": "Automatic",
    "Bloquear sesión": "Lock session",
    "Suspender equipo": "Suspend PC",
    "Reiniciar equipo": "Reboot PC",
    "Apagar equipo": "Shut down PC",
    "Experimental": "Experimental",
    "No se detectó ningún MiraBox/StreamDock compatible.": "No compatible MiraBox/StreamDock device detected.",
    "Conectado · {name}": "Connected · {name}",
    "(Seleccionar escena)": "(Select scene)",
    "{name} (no encontrada)": "{name} (not found)",
    "El HSV293S no dispone de pantalla táctil; el SDK no soporta actualización de firmware.": "The HSV293S has no touchscreen; the SDK does not support firmware updates.",

    # Preferences dialog
    "General": "General",
    "Iniciar al entrar en Ubuntu": "Launch on login",
    "Abre la aplicación automáticamente al iniciar sesión": "Opens the app automatically when you sign in",
    "Iniciar minimizada": "Start minimized",
    "Mantiene la ventana oculta en segundo plano al abrir": "Keeps the window minimized in the background on launch",
    "Minimizar a la bandeja al cerrar": "Minimize to tray on close",
    "Sigue activo en segundo plano al cerrar la ventana; usa «Salir» en la bandeja o menú para cerrar por completo": "Keeps running in the background when closing the window; use “Quit” in the tray or menu to exit",
    "Mostrar MiraBox Control": "Show MiraBox Control",
    "Despertar MiraBox": "Wake MiraBox",
    "Salir": "Quit",
    "Ejecutándose en segundo plano en la bandeja": "Running in the background in the system tray",
    "Animación al iniciar": "Startup animation",
    "Muestra la animación del logo y título al abrir la aplicación": "Shows the animated logo and title on launch",
    "El HSV293S no dispone de pantalla táctil; el SDK no soporta actualización de firmware ni apagado temporizado.": "The HSV293S has no touchscreen; the SDK does not support firmware updates or timed sleep.",
    "No conectado": "Not connected",
    "Brillo LCD": "LCD brightness",
    "Logo de arranque": "Boot logo",
    "Establece una imagen fija al encender el MiraBox": "Sets a static image shown when MiraBox powers on",
    "Subir logo…": "Upload logo…",
    "Restaurar logo al cerrar": "Restore logo on close",
    "Vuelve a mostrar el logo de arranque al salir de la aplicación": "Shows the boot logo again when exiting the app",
    "Poner en reposo": "Enter sleep",
    "Apaga la pantalla ahora; pulsa cualquier tecla física para encender": "Turns off the screen now; press any physical key to wake",
    "Dormir ahora": "Sleep now",
    "Apariencia de teclas": "Key appearance",
    "Mostrar títulos": "Show titles",
    "Dibuja el nombre de la tecla sobre su icono": "Draws the key title over its icon",
    "Posición del título": "Title position",
    "Arriba": "Top",
    "Abajo": "Bottom",
    "Tamaño de fuente": "Font size",
    "Fondo de pantalla general": "Global wallpaper",
    "Sin fondo personalizado (5×3)": "No custom wallpaper (5×3)",
    "Elegir fondo…": "Choose wallpaper…",
    "Quitar": "Remove",
    "Datos y actualizaciones": "Data & updates",
    "Buscar actualizaciones automáticamente": "Check for updates automatically",
    "Comprueba nuevas versiones en GitHub al iniciar": "Checks GitHub for new versions on startup",
    "Versión instalada": "Installed version",
    "Buscar ahora": "Check now",
    "Carpeta de configuración": "Config folder",
    "Abrir": "Open",
    "Restablecer escena": "Reset scene",
    "Limpia todas las teclas de la escena actual": "Clears all keys in the current scene",
    "Restablecer": "Reset",

    # Presets dialog
    "Presets populares": "Popular presets",
    "Plantillas listas para 15 teclas": "Ready-to-use 15-key templates",
    "Aplicar preset": "Apply preset",
    "Añadir como nueva escena": "Add as new scene",
    "Reemplazar escena actual": "Replace current scene",
    "Requisitos": "Requirements",

    # PRESETS names, descriptions, requirements
    "Streaming · OBS Studio": "Streaming · OBS Studio",
    "Atajos habituales para emitir y controlar audio. Los controles de escenas y emisión se dejan editables para que coincidan con tus hotkeys de OBS.": "Common shortcuts to stream and control audio. Scene and stream controls stay editable to match your OBS hotkeys.",
    "OBS Studio y, opcionalmente, Firefox/Discord": "OBS Studio and optionally Firefox/Discord",
    "Streaming · Escenas OBS": "Streaming · OBS Scenes",
    "Complemento para directos: emisión, grabación y escenas mediante atajos configurables en OBS.": "Live-stream companion: streaming, recording, and scenes using configurable OBS hotkeys.",
    "Configura los mismos atajos en Ajustes → Atajos de OBS": "Set the same hotkeys in OBS Settings → Hotkeys",
    "Reuniones · Meet y Zoom": "Meetings · Meet & Zoom",
    "Abre herramientas de reunión y deja a mano los controles globales de audio.": "Opens meeting tools and keeps global audio controls close at hand.",
    "Firefox para Meet; Zoom si está instalado": "Firefox for Meet; Zoom if installed",
    "Productividad · Ubuntu": "Productivity · Ubuntu",
    "Accesos rápidos a aplicaciones comunes, capturas y edición básica de texto.": "Quick access to common apps, screenshots, and basic text editing.",
    "Aplicaciones habituales de Ubuntu": "Standard Ubuntu apps",
    "Desarrollo · VS Code y Terminal": "Development · VS Code & Terminal",
    "Atajos clave de VS Code, búsqueda global, Git y terminal integrado. Cambia automáticamente al enfocar VS Code.": "Core VS Code shortcuts, global search, Git, and integrated terminal. Auto-switches when focusing VS Code.",
    "VS Code, Terminal y Git; edita los comandos si usas otro editor": "VS Code, Terminal, and Git; edit commands if you use another editor",
    "Escritorio y ventanas · GNOME": "Desktop & Windows · GNOME",
    "Navegación rápida de ventanas, escritorios virtuales, bloqueo de pantalla, volumen y brillo en Ubuntu GNOME.": "Fast window navigation, workspaces, screen lock, volume, and brightness on Ubuntu GNOME.",
    "Ubuntu / GNOME con atajos por defecto": "Ubuntu / GNOME with default shortcuts",
    "Oficina · Correo y documentos": "Office · Mail & Documents",
    "Correo, calendario, suite ofimática, acciones de edición y textos rápidos editables para respuestas frecuentes.": "Mail, calendar, office suite, editing actions, and editable quick replies.",
    "Thunderbird o navegador web; LibreOffice opcional": "Thunderbird or web browser; LibreOffice optional",
    "Diseño · GIMP, Inkscape y Figma": "Design · GIMP, Inkscape & Figma",
    "Accesos a editores gráficos y atajos frecuentes de zoom, capas, guardado y exportación.": "Shortcuts to graphic editors plus zoom, layers, save, and export hotkeys.",
    "GIMP, Inkscape o Figma en el navegador": "GIMP, Inkscape, or Figma in the browser",
    "Edición multimedia": "Media Editing",
    "Abre editores habituales y coloca a mano operaciones de guardar, deshacer y audio.": "Opens media editors with save, undo, and audio controls within reach.",
    "Kdenlive, GIMP y VLC deben estar instalados para abrirlos": "Kdenlive, GIMP, and VLC must be installed to launch them",
    "Música y podcast": "Music & Podcast",
    "Controles multimedia y accesos a reproductores y bibliotecas de audio.": "Media controls and quick access to players and audio libraries.",
    "Spotify opcional; las teclas multimedia controlan el reproductor activo": "Spotify optional; media keys control the active player",
    "Gaming · Steam y Discord": "Gaming · Steam & Discord",
    "Lanza Steam y Discord con controles rápidos de audio, micrófono, música, brillo y capturas.": "Launches Steam and Discord with quick audio, mic, music, brightness, and screenshot controls.",
    "Steam y Discord; configura el atajo de Deafen en Discord si lo usas": "Steam and Discord; set the Deafen hotkey in Discord if you use it",
    "Sistema y Homelab": "System & Homelab",
    "Plantilla pública para administración local: terminal, monitor, archivos y snippets editables de SSH, Docker y paneles web.": "Public template for local admin: terminal, system monitor, files, and editable SSH, Docker, and dashboard snippets.",
    "Edita la URL del panel web y el comando SSH con tus propios datos": "Edit the dashboard URL and SSH command with your own values",

    # Sequence editor
    "Secuencia de acciones": "Action sequence",
    "Un paso por línea. Tipos admitidos: app:, cmd:, url:, hotkey:, text:, delay:<ms>": "One step per line. Supported types: app:, cmd:, url:, hotkey:, text:, delay:<ms>",
    "Cancelar": "Cancel",
    "Guardar pasos": "Save steps",

    # Common dialogs / file filters / messages
    "Aceptar": "OK",
    "Confirmar": "Confirm",
    "Crear": "Create",
    "Crear escena": "Create scene",
    "Eliminar": "Delete",
    "Aplicar": "Apply",
    "Proceso": "Process",
    "ej. obs, firefox": "e.g. obs, firefox",
    "MiraBox Space (web)": "MiraBox Space (web)",
    "Guía de inicio (web)": "Getting started guide (web)",
    "Cambiar…": "Change…",
    "Elegir…": "Choose…",
    "Elegir icono…": "Choose icon…",
    "Elegir imagen para esta tecla": "Choose image for this key",
    "Imagen fija guardada en la memoria interna del dispositivo": "Static image stored in the device's internal memory",
    "Mostrar fondo de arranque al cerrar": "Show boot logo on close",
    "Limpia las teclas y deja el logo de arranque visible al salir de la app": "Clears keys and leaves the boot logo visible when exiting the app",
    "Apaga la luz LCD; pulsa cualquier tecla física para encender": "Turns off LCD light; press any physical key to wake",
    "Apagar luz": "Turn off light",
    "Mostrar títulos sobre iconos": "Show titles over icons",
    "Añade una franja legible con el nombre de cada tecla": "Adds a readable bar with each key's name",
    "Entre 8 y 18 puntos": "Between 8 and 18 points",
    "Fondo general de teclas": "Global key wallpaper",
    "Ninguno (colores por icono)": "None (per-icon colors)",
    "Quitar fondo": "Remove wallpaper",
    "Fondo general quitado": "Global wallpaper removed",
    "Fondo general aplicado en las 15 teclas": "Global wallpaper applied to all 15 keys",
    "Seleccionar fondo general (5×3)": "Select global wallpaper (5×3)",
    "Imágenes (PNG, JPG, WebP, BMP)": "Images (PNG, JPG, WebP, BMP)",
    "Comprueba nuevas versiones al iniciar y cada 6 horas": "Checks for new versions on startup and every 6 hours",
    "Código fuente (Git)": "Source checkout (Git)",
    "Paquete .deb (GitHub Releases)": ".deb package (GitHub Releases)",
    "Versión instalada: v{v}": "Installed version: v{v}",
    "Restablecer datos": "Reset data",
    "Reinicia la escena actual o borra toda la configuración": "Resets the current scene or clears all configuration",
    "Escena actual": "Current scene",
    "Todo": "Everything",
    "CONFIGURACIONES": "PRESETS",
    "VISTA PREVIA · 5 × 3": "PREVIEW · 5 × 3",
    "Aplicaciones: {req}": "Requirements: {req}",
    "Una acción por línea. Pulsa un chip para insertar una plantilla:": "One action per line. Click a chip to insert a template:",
    "+ App": "+ App",
    "+ Comando": "+ Command",
    "+ URL": "+ URL",
    "+ Atajo": "+ Hotkey",
    "+ Texto": "+ Text",
    "+ Pausa": "+ Delay",
    "Guardar secuencia": "Save sequence",
    "Secuencia guardada": "Sequence saved",
    "Escena «{name}» importada ({pages} pág., {keys} teclas)": "Scene “{name}” imported ({pages} pg., {keys} keys)",
    "Escena «{name}» importada ({pages} pág., {keys} teclas, {folders} carpetas)": "Scene “{name}” imported ({pages} pg., {keys} keys, {folders} folders)",
    "Todos los archivos": "All files",
    "Exportar escena": "Export scene",
    "Importar escena (Linux / Windows)": "Import scene (Linux / Windows)",
    "Escena MiraBox (.json)": "MiraBox Scene (.json)",
    "Perfil StreamDock (.SDProfile)": "StreamDock Profile (.SDProfile)",
    "Escenas compatibles (.json, .SDProfile)": "Compatible scenes (.json, .SDProfile)",
    "Escena exportada (.json)": "Scene exported (.json)",
    "Escena exportada como .SDProfile (compatible con Windows/macOS)": "Scene exported as .SDProfile (Windows/macOS compatible)",
    "No se pudo exportar": "Could not export",
    "No se pudo importar": "Could not import",
    "Acciones de Windows para revisar": "Windows actions to review",
    "Crear carpeta": "Create folder",
    "Nombre de la carpeta": "Folder name",
    "Nombre de la escena": "Scene name",
    "Nombre de la página": "Page name",
    "Escena creada": "Scene created",
    "Escena eliminada": "Scene deleted",
    "Página añadida": "Page added",
    "Página eliminada": "Page deleted",
    "Fondo actualizado": "Wallpaper updated",
    "Fondo eliminado": "Wallpaper removed",
    "Icono actualizado": "Icon updated",
    "Icono eliminado": "Icon removed",
    "Actualización": "Update",
    "Actualizar": "Update",
    "Actualizar (Git)": "Update (Git)",
    "Actualizando…": "Updating…",
    "Actualización instalada": "Update installed",
    "Actualización instalada · reinicia para aplicar": "Update installed · restart to apply",
    "La nueva versión se ha instalado correctamente. ¿Quieres reiniciar MiraBox Control ahora?": "The new version has been installed. Restart MiraBox Control now?",
    "MiraBox Control v{v} está al día": "MiraBox Control v{v} is up to date",
    "Nueva versión disponible: {latest} (tienes v{current}).": "New version available: {latest} (you have v{current}).",
    "Hay {latest} nuevos en el repositorio Git.": "There are {latest} new commits on the Git repository.",
    "No se pudo abrir el archivo": "Could not open file",
    "No se pudo guardar el archivo": "Could not save file",
    "Elegir icono": "Choose icon",
    "Elegir fondo de pantalla": "Choose wallpaper",
    "Elegir logo de arranque": "Choose boot logo",
    "Imágenes": "Images",
    "Escena no eliminada": "Scene not deleted",
    "Debe haber al menos una escena.": "At least one scene must remain.",
    "Escena «{name}» eliminada": "Scene “{name}” deleted",
    "¿Eliminar la escena «{name}»?": "Delete scene “{name}”?",
    "Esta acción no se puede deshacer.": "This action cannot be undone.",
    "¿Eliminar la página «{name}»?": "Delete page “{name}”?",
    "¿Restablecer la escena «{name}»?": "Reset scene “{name}”?",
    "Se borrarán todas las teclas de la escena actual.": "All keys in the current scene will be cleared.",
}

TRANSLATIONS = {
    "es": {},
    "en": EN,
}


def tr(text: str, **kwargs) -> str:
    """Translate a Spanish source string into the active language."""
    if not text:
        return text
    table = TRANSLATIONS.get(_RESOLVED_LANG, {})
    out = table.get(text, text)
    if kwargs:
        try:
            return out.format(**kwargs)
        except Exception:
            return out
    return out
