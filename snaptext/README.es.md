# 📷 SnapText — OCR de Captura de Pantalla para Linux

**[🇺🇸 English](README.md) · [🇪🇸 Español](README.es.md)**

[![Linux](https://img.shields.io/badge/Platform-Ubuntu%20%7C%20GNOME%20Wayland-orange?logo=linux)](https://github.com/blakpat/Linux)
[![GTK4](https://img.shields.io/badge/UI-GTK4%20%2B%20Libadwaita-blue?logo=gnome)](https://gnome.org)
[![OCR](https://img.shields.io/badge/OCR-RapidOCR%20Offline-teal)](https://github.com/RapidAI/RapidOCR)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

**SnapText** es una aplicación nativa de escritorio para Linux (**GTK4 + Libadwaita + RapidOCR**) creada para Ubuntu / GNOME Wayland. Selecciona cualquier área de la pantalla y SnapText extrae el texto localmente sin conexión, lo copia automáticamente al portapapeles, te notifica y lo guarda en un historial editable y buscable.

---

## 📸 Capturas de pantalla

<p align="center">
  <img src="assets/preview-main.png" alt="SnapText Ventana principal — Historial, vista previa y editor OCR" width="100%"/>
</p>

*Área de trabajo principal con historial de capturas buscable, elementos fijados, vista previa en miniatura, badge de confianza OCR, acciones rápidas (copiar, unir líneas, limpiar, re-escanear, exportar `.txt`, abrir URL detectada) y texto extraído editable.*

<p align="center">
  <img src="assets/preview-welcome.png" alt="SnapText Pantalla de bienvenida" width="49%"/>
  <img src="assets/preview-shortcut.png" alt="SnapText Diálogo de atajo global" width="49%"/>
</p>

<p align="center">
  <em>Izquierda: vista de bienvenida vacía con soporte de arrastrar y soltar. Derecha: grabador interactivo de atajos globales de GNOME con presets en un clic.</em>
</p>

<p align="center">
  <img src="assets/preview-preferences.png" alt="SnapText Diálogo de preferencias" width="85%"/>
</p>

*Preferencias de comportamiento de ventana, idioma de OCR, copia automática al portapapeles, notificaciones, formato y vigilancia de la carpeta de capturas.*

---

## ✨ Características

- **Captura de pantalla nativa en Wayland**: Usa `org.freedesktop.portal.Screenshot` para una selección interactiva fluida sin trucos de X11.
- **OCR multiidioma offline (RapidOCR + ONNX Runtime)**: Reconocimiento local de alta precisión para español/acentos latinos (`á, é, í, ó, ú, ñ, ü, ¿, ¡`), inglés y chino/inglés — tus capturas nunca salen de tu equipo.
- **Configuración de atajo global desde la app (`Ctrl+K`)**: Haz clic en la píldora de atajo en la barra superior para grabar cualquier combinación de teclas (p. ej. `Super + Shift + T` o `Ctrl + Alt + O`) o elegir un preset sugerido. Se registra directamente en GNOME (`gsettings`) sin tocar tus otros atajos.
- **Copia automática y notificaciones de escritorio**: Copia el texto extraído directamente al portapapeles y muestra una vista previa rápida en una notificación.
- **Historial editable y buscable**: Historial local en SQLite (`~/.local/share/snaptext/history.db`) con miniaturas, elementos fijados, búsqueda en vivo y autoguardado con debounce.
- **Acciones rápidas de texto**: Copiar, unir líneas cortadas en párrafos, limpiar espacios extra, re-escanear con otro idioma, guardar como `.txt` y abrir URLs detectadas con un clic.
- **Automatización opcional de carpeta**: Vigila tu carpeta de capturas (`~/Imágenes/Capturas de pantalla` o `~/Pictures/Screenshots`) para aplicar OCR automáticamente a cada nueva captura tomada con `PrtSc`.
- **Arrastrar y soltar + OCR de imágenes del portapapeles**: Arrastra archivos de imagen directamente a la ventana o pulsa `Ctrl+Shift+V` para aplicar OCR a una imagen copiada al portapapeles.

---

## 🚀 Instalación rápida

### Opción 1: Instalar desde GitHub Releases (`.deb`, Ubuntu / Debian)

Descarga `snaptext_<version>_all.deb` desde [Releases](https://github.com/blakpat/Linux/releases) e instálalo con `apt`:

```bash
sudo apt install ./snaptext_1.0.0_all.deb
```

*(En el primer inicio, SnapText crea un entorno virtual OCR en espacio de usuario en `~/.local/share/snaptext/venv` con RapidOCR, ONNX Runtime y Pillow. Se recomienda `wl-clipboard`, que `apt` instala automáticamente.)*

### Opción 2: Instalador en espacio de usuario (sin `sudo`)

Clona el repositorio (o extrae `snaptext-1.0.0-linux.tar.gz`) y ejecuta:

```bash
git clone https://github.com/blakpat/Linux.git
cd Linux/snaptext
./install.sh
```

El instalador realizará lo siguiente:
1. Verifica `python3`, `GTK4`, `Libadwaita` y las vinculaciones GI de `Notify`.
2. Crea un `.venv` local heredando los paquetes GI del sistema (usa `uv` si está instalado, si no `python3 -m venv`).
3. Instala `rapidocr`, `onnxruntime` y `pillow` dentro de `.venv`.
4. Instala el comando CLI (`~/.local/bin/snaptext`), el icono SVG y el lanzador `.desktop`.

> **Primera ejecución de OCR**: RapidOCR descarga el modelo ligero de reconocimiento ONNX (~7.5 MB para latín/español) una sola vez y lo guarda en caché local para uso sin conexión.

> **Compatibilidad**: SnapText funciona tanto en stacks modernos de GNOME (libadwaita ≥ 1.4, GTK ≥ 4.10, Python ≥ 3.11) como en versiones anteriores como Pop!_OS 22.04 / Ubuntu 22.04 (libadwaita 1.1, GTK 4.6, Python ≥ 3.10) mediante adaptadores en `src/snaptext/ui/compat.py`. Cuando la API moderna no está disponible, la interfaz recurre automáticamente a widgets compatibles (p. ej. `Gtk.FileChooserDialog`, vista dividida con `Gtk.Box`). En versiones recientes de GNOME mantiene los widgets nativos.

### Desinstalación

```bash
./uninstall.sh          # Elimina lanzador, icono, entrada .desktop y atajo global
./uninstall.sh --purge  # Además borra la BD de historial, ajustes y .venv
```

---

## 🖥️ Uso

Lanza **SnapText** desde el menú de aplicaciones o ejecútalo en la terminal:

```bash
snaptext               # Abrir la ventana principal
snaptext --capture     # Capturar área de pantalla y extraer texto (usado por el atajo global)
snaptext --file <img/> # Extraer texto de un archivo de imagen
snaptext --background  # Iniciar en segundo plano con el modelo OCR precargado
```

### Atajos de teclado (en la app)

| Atajo | Acción |
| :--- | :--- |
| `Ctrl+N` | Capturar área de pantalla |
| `Ctrl+O` | Abrir archivo de imagen |
| `Ctrl+Shift+V` | OCR de imagen desde el portapapeles |
| `Ctrl+K` | Configurar atajo global de GNOME |
| `Ctrl+,` | Abrir preferencias |
| `Ctrl+F` | Buscar en el historial de capturas |
| `Ctrl+Q` | Salir de SnapText |

---

## 🗂️ Estructura del proyecto

```text
snaptext/
├── assets/io.github.snaptext.App.svg
├── desktop/io.github.snaptext.App.desktop
├── install.sh
├── uninstall.sh
├── pyproject.toml
├── src/snaptext/
│   ├── app.py                  # Ciclo de vida Adw.Application, CLI single-instance y worker OCR
│   ├── capture.py              # Integración D-Bus con org.freedesktop.portal.Screenshot
│   ├── clipboard_notify.py     # Portapapeles Wayland y notificaciones de escritorio
│   ├── config.py               # Ajustes JSON (~/.config/snaptext/settings.json)
│   ├── ocr.py                  # Caché RapidOCR, orden de lectura y helpers de URL/email
│   ├── shortcuts.py            # Gestor directo de custom-keybindings de GNOME vía Gio.Settings
│   ├── storage.py              # Historial SQLite (~/.local/share/snaptext/history.db)
│   ├── watcher.py              # Vigilancia de carpeta con debounce y deduplicación SHA-256
│   └── ui/                     # Ventanas, diálogos y tema CSS GTK4 + Libadwaita
└── tests/
    └── test_core.py            # Pruebas unitarias + prueba OCR real offline ES/EN
```

---

## 🧪 Ejecutar pruebas

```bash
cd Linux/snaptext
.venv/bin/python -m pip install pytest   # o: uv pip install --python .venv/bin/python pytest
.venv/bin/pytest -v
```

---

## 📄 Licencia

Distribuido bajo la [Licencia MIT](LICENSE).
