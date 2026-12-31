# 🎙️ MeetNote — Grabadora y Transcriptora de Reuniones Offline para Linux

**[🇪🇸 Español](README.md) · [🇺🇸 English](README.en.md)**

[![Linux](https://img.shields.io/badge/Platform-Ubuntu%20%7C%20Pop!__OS%2022.04%2B-orange?logo=linux)](https://github.com/blakpat/Linux)
[![GTK4](https://img.shields.io/badge/UI-GTK4%20%2B%20Libadwaita-blue?logo=gnome)](https://gnome.org)
[![Whisper](https://img.shields.io/badge/ASR-faster--whisper%20Offline-teal)](https://github.com/SYSTRAN/faster-whisper)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

**MeetNote** es una aplicación nativa de escritorio para Linux (**GTK4 + Libadwaita + GStreamer + faster-whisper**) que graba reuniones (tu **micrófono** y el **audio del sistema** de Teams, Google Meet, Zoom o navegador al mismo tiempo) y las transcribe **100% offline** en tu equipo.

---

## 📸 Capturas de pantalla

<p align="center">
  <img src="assets/preview-main.png" alt="MeetNote — Ventana principal con transcripción dual-track y reproductor" width="100%"/>
</p>

*Vista principal con biblioteca buscable, badges de metadatos, reproductor integrado y transcripción separada por hablantes (`Tú` vs. `Reunión`) con saltos de tiempo clicables.*

<p align="center">
  <img src="assets/preview-recording.png" alt="MeetNote — Grabación en vivo con VU meters y marcadores" width="49%"/>
  <img src="assets/preview-welcome.png" alt="MeetNote — Pantalla de bienvenida" width="49%"/>
</p>

<p align="center">
  <em>Izquierda: grabación dual-track en vivo con medidores VU y marcadores rápidos. Derecha: pantalla de bienvenida con selector de modo y soporte de arrastrar y soltar.</em>
</p>

<p align="center">
  <img src="assets/preview-preferences.png" alt="MeetNote — Preferencias" width="75%"/>
</p>

*Preferencias de dispositivos de audio (PipeWire / PulseAudio), formato de almacenamiento, modelo Whisper offline y separación de hablantes.*

---

## ✨ Características

- **Grabación Dual-Track nativa (PipeWire / PulseAudio vía GStreamer)**:
  - Captura simultánea de **Micrófono + Audio del sistema**, **Solo micrófono** o **Solo audio del sistema**.
  - Separación automática de hablantes (**Tú** vs. **Reunión**) + **detección de múltiples personas (diarización ONNX con WeSpeaker ~25 MB, 100% offline y sin tokens)**: etiqueta `Participante 1`, `Participante 2`… con colores distintos y permite renombrar hablantes en toda la reunión o reasignar fragmentos con un clic.
  - **Previsualización de texto en vivo** mientras grabas (con interruptor en pantalla y modelo rápido `tiny`/`base` para mantener baja la CPU).
  - Medidores de nivel de audio en vivo (VU meters), temporizador tabular y **Pausar / Reanudar**.
  - Escritura segura en disco durante la grabación (compresión final a **FLAC**, **OGG Opus** o **WAV**).
- **Marcadores rápidos durante la llamada (`Ctrl+M`)**: Añade notas con marca de tiempo mientras hablas para saltar luego al momento exacto del audio.
- **Transcripción 100% Offline (`faster-whisper` / CTranslate2 `int8`)**:
  - Modelos seleccionables: `tiny`, `base`, `small` *(recomendado)*, `medium` y `large-v3-turbo`.
  - Soporte de idiomas: Automático, Español, Inglés, Catalán, Francés, Alemán, Portugués e Italiano.
  - Filtro de silencio (**VAD**), progreso en tiempo real con segmentos en streaming y botón **Cancelar**.
  - Usa **PyAV** integrado: no requiere instalar `ffmpeg` manualmente.
- **Importación de archivos existentes**: Arrastra o importa `.wav`, `.mp3`, `.m4a`, `.ogg`, `.flac`, `.mp4`, `.webm`, `.mkv` o `.opus`.
- **Reproductor integrado**: Reproduce el audio de cada reunión y haz clic en cualquier marca de tiempo `[MM:SS]` de la transcripción o marcador para saltar directamente a ese segundo.
- **Biblioteca local buscable (SQLite)**: Busca por título, notas, marcadores o texto completo de la transcripción; fija reuniones importantes y edita títulos, notas y transcripciones con autoguardado.
- **Exportación completa**: Markdown (`.md`), texto plano (`.txt`), subtítulos (`.srt` y `.vtt`) y botón **Copiar prompt de resumen (IA)** listo para pegar en cualquier asistente sin enviar audio a la nube.
- **Compatible con Ubuntu / Pop!_OS 22.04 LTS y Ubuntu 24.04 / 25.10** (Libadwaita 1.1+ y Python 3.10+).

---

## 🚀 Instalación rápida

### Opción 1: Instalador en espacio de usuario (sin `sudo`)

```bash
cd Linux/meetnote
./install.sh
```

El instalador verifica `python3`, GTK4, Libadwaita, GStreamer y `pactl`, crea `.venv` (usando `uv` si está disponible) e instala `faster-whisper`, el comando `~/.local/bin/meetnote`, el icono SVG y el lanzador `.desktop`.

> **Primera transcripción**: `faster-whisper` descarga el modelo seleccionado (p. ej. `small` ~480 MB) una sola vez en caché local para usarlo sin conexión.

### Opción 2: Paquete `.deb`

```bash
./packaging/build-release.sh
sudo apt install ./dist/meetnote_1.0.0_all.deb
```

### Desinstalación

```bash
./uninstall.sh          # Elimina lanzador, icono y entrada .desktop
./uninstall.sh --purge  # Además borra grabaciones, BD SQLite, ajustes y .venv
```

---

## 🖥️ Uso y CLI

```bash
meetnote                 # Abrir la ventana principal
meetnote --record        # Iniciar grabación inmediatamente
meetnote --toggle        # Iniciar o detener la grabación actual (útil para atajo global)
meetnote --file <audio>  # Importar y transcribir un archivo de audio o vídeo
meetnote --background    # Iniciar en segundo plano sin mostrar ventana
```

### Atajos de teclado

| Atajo | Acción |
| :--- | :--- |
| `Ctrl+R` | Iniciar / detener grabación |
| `Ctrl+M` | Añadir marcador rápido |
| `Ctrl+O` | Importar archivo de audio / vídeo |
| `Ctrl+F` | Buscar reuniones y transcripciones |
| `Ctrl+,` | Abrir preferencias |
| `Ctrl+Q` | Salir |

---

## 🗂️ Estructura del proyecto

```text
meetnote/
├── assets/io.github.meetnote.App.svg
├── desktop/io.github.meetnote.App.desktop
├── install.sh
├── uninstall.sh
├── pyproject.toml
├── packaging/build-release.sh
├── src/meetnote/
│   ├── app.py                  # Ciclo de vida Adw.Application, CLI y orquestación
│   ├── audio_devices.py        # Detección PipeWire/PulseAudio con pactl (locale-safe)
│   ├── config.py               # Ajustes JSON (~/.config/meetnote/settings.json)
│   ├── exporter.py             # Exportación .md, .txt, .srt, .vtt y prompt de resumen
│   ├── notify.py               # Notificaciones libnotify y portapapeles GTK4
│   ├── player.py               # Reproductor GStreamer playbin con seek
│   ├── recorder.py             # Grabador dual-track GStreamer + VU meters + mezcla WAV/FLAC/OGG
│   ├── storage.py              # Repositorio SQLite (~/.local/share/meetnote/meetings.db)
│   ├── transcriber.py          # Motor offline faster-whisper con atribución dual-track
│   └── ui/                     # Interfaz GTK4 + Libadwaita 1.1+ y tema CSS
└── tests/
    └── test_core.py            # Pruebas unitarias
```

---

## 🧪 Pruebas

```bash
.venv/bin/python -m pytest -v
```

---

## 📄 Licencia

Distribuido bajo licencia [MIT](LICENSE).

