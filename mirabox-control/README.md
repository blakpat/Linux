# ⌨️ MiraBox Control

**[🇪🇸 Español](README.md) · [🇺🇸 English](README.en.md)**

[![Linux](https://img.shields.io/badge/Platform-Ubuntu%2024.04%20x86__64-orange?logo=ubuntu&logoColor=white)](https://github.com/blakpat/Linux)
[![GTK4](https://img.shields.io/badge/UI-GTK4%20%2B%20Libadwaita%201.5-3584e4?logo=gnome&logoColor=white)](https://gnome.org)
[![Wayland & X11](https://img.shields.io/badge/Session-Wayland%20%7C%20X11-2ec27e)](https://github.com/blakpat/Linux/tree/main/mirabox-control)
[![Hardware](https://img.shields.io/badge/Hardware-HSV293S%20(5548%3A6670)-6f42c1)](https://github.com/blakpat/Linux/releases)
[![Release](https://img.shields.io/github/v/release/blakpat/Linux?filter=mirabox-control-v*&label=Release&color=3584e4)](https://github.com/blakpat/Linux/releases)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](../LICENSE)

Controlador de escritorio nativo (**GTK4 + libadwaita 1.5**) para **MiraBox HSV293S / Stream Dock 293S** (`5548:6670`) en Linux. Sigue la organización documentada de StreamDock: barra superior, escenas, vista del dispositivo, biblioteca de funciones y propiedades de la tecla.

## Capturas de pantalla

<p align="center">
  <img src="assets/preview-main.png" alt="MiraBox Control — Ventana principal con escenas, matriz 5×3, inspector de tecla y biblioteca de acciones" width="100%"/>
</p>

*Ventana principal en GTK4 + Libadwaita 1.5 con escenas vinculadas a aplicaciones, bisel hardware 5×3, inspector nativo y biblioteca de acciones agrupada en español.*

<p align="center">
  <img src="assets/preview-presets.png" alt="MiraBox Control — Presets populares" width="49%"/>
  <img src="assets/preview-settings.png" alt="MiraBox Control — Ajustes" width="49%"/>
</p>

<p align="center">
  <em>Izquierda: 12 presets públicos listos para usar con vista previa 5×3. Derecha: ajustes nativos con aplicación instantánea.</em>
</p>

<p align="center">
  <img src="assets/preview-flow.png" alt="MiraBox Control — Editor de secuencia de acciones" width="75%"/>
</p>

## Sistemas soportados

| Sistema operativo / entorno | Arquitectura | Estado | Notas |
| :--- | :---: | :---: | :--- |
| **Ubuntu 24.04 LTS** (GNOME) | `x86_64` | ✅ Soportado | Paquete `.deb` oficial (Wayland y X11), probado con Python 3.12 y Libadwaita 1.5. |
| **Derivadas de Ubuntu 24.04** (Linux Mint 22, Pop!_OS 24.04, etc.) | `x86_64` | ⚠️ Compatible | Compatible con el `.deb` si incluye Python 3.12 y Libadwaita ≥ 1.5 (no probado en CI). |
| **Otras distros Linux** (Fedora, Arch, etc.) | `x86_64` | 🔧 Solo fuente | Sin paquete `.deb`; requiere GTK4, Libadwaita ≥ 1.5, Python ≥ 3.10 y `libhidapi`. |
| **Ubuntu 22.04 LTS / Debian 12** | `x86_64` | ❌ No soportado | El paquete `.deb` requiere Python 3.12 y Libadwaita ≥ 1.5 (`Adw.PreferencesDialog` / `Adw.AlertDialog`). |
| **Linux ARM64 (`aarch64`)** | `arm64` | ❌ No soportado | El binario `libtransport.so` incluido del SDK oficial es solo `linux-amd64`. |
| **Windows / macOS** | — | ❌ No soportado | Aplicación nativa Linux. |

### Compatibilidad por sesión gráfica

| Acción | Wayland (GNOME) | X11 |
| :--- | :---: | :---: |
| Audio (`volumen`, `mute`, `mic`) | ✅ `wpctl` / `pactl` / `amixer` | ✅ `wpctl` / `pactl` / `amixer` / `xdotool` |
| Multimedia (`play`, `next`, `prev`) | ✅ MPRIS D-Bus (o `playerctl`) | ✅ MPRIS D-Bus (o `playerctl` / `xdotool`) |
| Captura interactiva | ✅ Portal XDG `Screenshot` | ✅ Portal XDG / `gnome-screenshot` |
| Atajos y texto (`hotkey`, `text`) | ✅ Portal `RemoteDesktop` v2 (+ D-Bus directo GNOME) | ✅ `xdotool` |
| Cambio automático por app activa | ⚠️ Solo ventanas XWayland (`xdotool`) | ✅ Completo |

## Dispositivos compatibles

La interfaz adapta automáticamente la vista del bisel (con o sin barra lateral de 3 widgets), la resolución de iconos y el mapeo de teclas según el modelo detectado por USB.

| Modelo | VID:PID | Teclas | Barra lateral (3 LCD) | Estado |
| :--- | :---: | :---: | :---: | :---: |
| **MiraBox HSV293S / Stream Dock 293S** | `5548:6670` | 15 (5×3) | ✅ `80×80` | ✅ Probado |
| **Stream Dock 293sV3** | `6603:1014` | 15 (5×3) | ✅ `96×96` | 🧪 Experimental |
| **Stream Dock 293** | `5500:1001` | 15 (5×3) | — | 🧪 Experimental |
| **Stream Dock 293V3** | `6603:1005`, `1006`, `1010` | 15 (5×3) | — | 🧪 Experimental |
| **Stream Dock M18** | `5548:1000`, `6603:1009`, `1012` | 15 (5×3) | — | 🧪 Experimental |
| **Stream Dock Mini / XL** | varios | 6 / 32 | — | 🚧 Próximamente |
| **M3 / N1 / N3 / N4 / N4Pro / H1Pro / K1Pro** | varios | 6–20 + ruedas | Parcial | 🚧 Próximamente |

> Los modelos marcados como **Experimental** ya están incluidos en `99-mirabox.rules` y en la detección automática a partir del SDK oficial `StreamDock`, pero aún están pendientes de validación en hardware real. Si tienes uno, ¡cualquier issue/PR con feedback es bienvenido!

## Requisitos

- **Sistema operativo**: Ubuntu 24.04 LTS x86_64 (Python 3.12).
- **Hardware**: MiraBox HSV293S / Stream Dock 293S conectado por USB (VID `5548`, PID `6670`).
- **Dependencias de escritorio**: `gir1.2-gtk-4.0`, `gir1.2-adw-1`, `python3-gi`, `xdotool`, `libhidapi-libusb0` y `libusb-1.0-0` (APT las instala automáticamente al usar el `.deb`).

## Instalación

### Opción 1: Instalar desde GitHub Releases (recomendado)

1. Ve a la página de **[Releases](https://github.com/blakpat/Linux/releases)** y busca la última versión `MiraBox Control vX.Y.Z`.
2. Descarga `mirabox-control_X.Y.Z_amd64.deb` (y opcionalmente `SHA256SUMS.txt`).
3. *(Opcional)* Verifica la integridad del paquete en la carpeta donde lo descargaste:

```bash
sha256sum -c SHA256SUMS.txt
```

4. Instala el paquete con APT:

```bash
sudo apt install ./mirabox-control_X.Y.Z_amd64.deb
```

5. **Desconecta y vuelve a conectar** el cable USB del MiraBox para que Ubuntu aplique la regla `udev` de permisos (`5548:6670`).
6. Abre **MiraBox Control** desde el menú de aplicaciones o ejecutando `mirabox-control`.

> **¿Aún no ves una Release para la última versión?** Puedes compilar el `.deb` localmente con la Opción 2.

### Opción 2: Compilar el paquete `.deb` desde el código fuente

```bash
git clone https://github.com/blakpat/Linux.git
cd Linux/mirabox-control

sudo apt update
sudo apt install python3-venv python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 xdotool libhidapi-libusb0 libusb-1.0-0 dpkg-dev

python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
packaging/build-deb.sh
deactivate

sudo apt install ./build/mirabox-control_0.6.7_amd64.deb
```

El archivo generado queda en `build/mirabox-control_<versión>_amd64.deb` (la carpeta `build/` no está en Git). Después de instalar, **desconecta y vuelve a conectar** el MiraBox.

### Actualizar o reinstalar

- **Nueva versión**: descarga o compila el nuevo `.deb` y ejecuta `sudo apt install ./mirabox-control_X.Y.Z_amd64.deb`. Tu perfil en `~/.config/mirabox-control/profile.json` se conserva.
- **Misma versión (reinstalación)**: añade `--reinstall`:

```bash
sudo apt install --reinstall ./mirabox-control_0.6.7_amd64.deb
```

- **Comprobar la versión instalada**:

```bash
dpkg-query -W mirabox-control
```

### Desinstalar

```bash
sudo apt remove mirabox-control
```

Tu configuración se guarda en `~/.config/mirabox-control/`. Si también quieres borrarla:

```bash
rm -rf ~/.config/mirabox-control
```

### Solución de problemas

- **No se detecta el dispositivo (`5548:6670`)**: comprueba que aparece en `lsusb | grep 5548:6670`, cierra cualquier otra app que use el MiraBox y desconecta/vuelve a conectar el USB para que aplique `/lib/udev/rules.d/99-mirabox.rules`.
- **Ver logs de diagnóstico**: `~/.config/mirabox-control/app.log`.
- **No aparecen los cambios tras actualizar**: cierra cualquier ventana/proceso previo de `mirabox-control` y verifica la versión con `dpkg-query -W mirabox-control`.

## Funciones implementadas

- Escenas: crear, renombrar, duplicar, borrar, importar/exportar y vincular a un proceso de escritorio para cambio automático.
- Páginas: crear, renombrar, navegar y saltar a una página desde una tecla.
- Biblioteca con búsqueda y asignación por arrastre, para Toolbox, multimedia, navegación StreamDock y controles del dispositivo.
- Teclas: abrir aplicación/comando, abrir URL, hotkey, texto, Operation Flow de varios pasos, carpetas, cambio de escena, navegación de páginas, controles multimedia y brillo.
- Iconos locales, títulos, copiar/pegar configuración y propiedades de tecla.
- Ajustes generales, inicio de sesión, inicio minimizado, brillo LCD y logo fijo de arranque.
- 12 presets públicos con vista previa 5×3, iconos transparentes incluidos y auto-cambio de escena: Streaming/OBS, Escenas OBS, Reuniones, Productividad Ubuntu, Desarrollo (VS Code y Terminal), Escritorio GNOME, Oficina, Diseño (GIMP/Inkscape/Figma), Edición multimedia, Música y podcast, Gaming (Steam/Discord) y Sistema y Homelab.
- Perfil guardado en `~/.config/mirabox-control/profile.json`.

La documentación oficial también describe el Store/MiraBox Space, plugins externos, actualización de firmware, temporizador de pantalla y controles de modelos con perillas/táctil. El HSV293S solo presenta 15 teclas físicas al protocolo, y el SDK abierto no implementa el actualizador de firmware ni el servicio de tienda. Los plugins de Windows/macOS no se pueden instalar como plugins nativos de Ubuntu. Este paquete abre MiraBox Space en el navegador; los plugins de la comunidad se pueden añadir cuando exista una integración Linux compatible.

## SDK y protocolo del HSV293S

Este firmware informa eventos de pulsación, sin eventos independientes de soltar. El SDK de MiraBox documenta iconos estáticos para la familia 293S V2; el editor carga imágenes fijas en las 15 teclas. El logo de arranque se escribe una vez con las dimensiones/orientación del SDK, no como imagen dinámica.
