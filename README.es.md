# 🐧 Automatización y Gestión de Endpoints en Linux

**[🇺🇸 English](README.md) · [🇪🇸 Español](README.es.md)**

Una colección seleccionada de scripts de automatización, integraciones de endpoints y herramientas de administración de sistemas listas para producción en estaciones de trabajo y servidores Linux.

---

## 📂 Proyectos y Scripts

### 🌌 [Integración de Microsoft Entra ID (Azure AD) mediante Himmelblau](entra-id-himmelblau/README.es.md)
- **Ruta**: `entra-id-himmelblau/setup_himmelblau.sh`
- **Descripción**: Instalación automatizada, configuración de PAM/NSS, Windows Hello (TPM+PIN) y unión a Entra ID para Ubuntu 22.04, 24.04 y 25.10.
- **Modos**: TUI interactiva (Whiptail) y desatendido (`--auto`).

### 🖱️ [Mouse Jiggler para Pop!_OS y Ubuntu](mouse-jiggler/README.es.md)
- **Ruta**: `mouse-jiggler/install.sh`
- **Descripción**: Utilidad nativa y ligera de bandeja GNOME / AppIndicator y widget flotante que mueve el cursor píxeles de forma imperceptible para evitar el bloqueo de pantalla y mantener activos Teams/Slack.
- **Características**: Interruptor en la bandeja (`🟢 ON` / `⚪ OFF`), intervalos configurables (10s-5m), detección inteligente de inactividad, comandos CLI (`--toggle`, `--move-now`) e inicio automático.

### ⚡ [Tabby Connection Homepage Pro](tabby-connection-homepage-pro/README.es.md)
- **Ruta**: `tabby-connection-homepage-pro/install.sh`
- **Descripción**: Plugin mejorado de página de inicio de conexiones para Tabby Terminal con interfaz moderna, categorías desplegables, selectores de color personalizados, interruptores de visibilidad, soporte multiidioma (i18n) y cierre al hacer clic fuera.
- **Instalación**: Instalador automatizado en 1 clic (`./install.sh`) o modo desarrollo por enlace simbólico (`./install.sh --link`).

### 📷 [SnapText — OCR de Captura de Pantalla](snaptext/README.es.md)
- **Ruta**: `snaptext/install.sh`
- **Descripción**: Aplicación de escritorio nativa GTK4 + Libadwaita para Ubuntu / GNOME Wayland que captura áreas de pantalla, extrae texto sin conexión con RapidOCR (español, inglés y europeos), copia automáticamente al portapapeles con notificaciones, mantiene un historial editable y buscable, y permite grabar un atajo global personalizado de GNOME desde la propia interfaz.
- **Instalación**: Instalador en espacio de usuario (`./install.sh`, sin `sudo`) con soporte CLI (`--capture`, `--file`, `--background`).

### 🎙️ [MeetNote — Grabadora y Transcriptora de Reuniones Offline](meetnote/README.md)
- **Ruta**: `meetnote/install.sh`
- **Descripción**: Aplicación de escritorio nativa GTK4 + Libadwaita (Ubuntu / Pop!_OS 22.04+) que graba micrófono y audio del sistema simultáneamente vía PipeWire / PulseAudio (GStreamer) con atribución de hablantes dual-track (`Tú` vs. `Reunión`), medidores VU en vivo, marcadores con marca de tiempo, reproductor integrado, biblioteca SQLite buscable, exportación (`.md`, `.txt`, `.srt`, `.vtt`, prompt de resumen IA) y transcripción 100% offline con `faster-whisper`.
- **Instalación**: Instalador en espacio de usuario (`./install.sh`, sin `sudo`) con soporte CLI (`--record`, `--toggle`, `--file`, `--background`).

### ⌨️ [MiraBox Control — Controlador Físico de Teclas](mirabox-control/README.md)
- **Ruta**: `mirabox-control/`
- **Descripción**: Aplicación de escritorio nativa GTK4 + Libadwaita para Ubuntu 24.04 x86_64 que configura el MiraBox HSV293S / Stream Dock 293S (15 teclas físicas, VID `5548` / PID `6670`, USB). Escenas y páginas, biblioteca de funciones con asignación por arrastre, propiedades de tecla, presets populares, brillo, logo de arranque e inicio automático.
- **Instalación**: Descarga el `.deb` desde [GitHub Releases](https://github.com/blakpat/Linux/releases) (`sudo apt install ./mirabox-control_*.deb`), o compílalo localmente desde el código fuente (ver [`mirabox-control/README.md`](mirabox-control/README.md)).

---

## 🛠️ Uso y Contribuciones

Siéntete libre de hacer fork, abrir issues o enviar PRs para mejorar los scripts y ampliar la compatibilidad con otras plataformas.

## 📄 Licencia
Distribuido bajo la [Licencia MIT](LICENSE).
