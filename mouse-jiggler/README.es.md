# 🖱️ Mouse Jiggler para Linux (Pop!_OS / Ubuntu)

**[🇺🇸 English](README.md) · [🇪🇸 Español](README.es.md)**

[![Linux](https://img.shields.io/badge/Platform-Pop!__OS%20%7C%20Ubuntu%20%7C%20Linux-orange?logo=linux)](https://github.com)
[![Python](https://img.shields.io/badge/Python-3.8%2B-blue?logo=python)](https://python.org)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Desktop](https://img.shields.io/badge/Desktop-GNOME%20%7C%20X11-purple)](https://gnome.org)

**Mouse Jiggler** es una utilidad nativa y ligera para Pop!_OS, Ubuntu y otras distribuciones Linux. Añade un botón interactivo y un indicador de estado directamente en la bandeja del sistema / panel (AppIndicator) que ejecuta movimientos sutiles del ratón periódicamente.

Evita que la pantalla se bloquee, detiene los temporizadores de inactividad de ahorro de energía y mantiene activas herramientas de comunicación como **Microsoft Teams, Slack, Discord y Zoom** para que no cambien automáticamente a *"Ausente"* o *"Inactivo"*.

---

## 📸 Vista previa

<p align="center">
  <img src="assets/app-menu-preview.png" alt="Menú de Mouse Jiggler" width="300"/>
</p>

*Menú interactivo en bandeja para Pop!_OS / Ubuntu con interruptor, movimiento instantáneo de 1px, intervalos configurables, opciones inteligentes y botón flotante.*

---

## ✨ Características

- 🎯 **Micro-movimientos imperceptibles**: Mueve el cursor 1 píxel y lo devuelve inmediatamente a su posición original (`+1px`, `-1px`). Reinicia el temporizador de inactividad sin interrumpir tu flujo de trabajo ni desplazar el puntero.
- 🟢 **Indicador en el panel**: Indicador visual con el estado en tiempo real (`🟢 ON` / `⚪ OFF`) situado en tu panel superior o inferior junto a los iconos de red, volumen y batería.
- 🧠 **Detección inteligente de inactividad**: Solo mueve el cursor cuando estás inactivo. Si estás moviendo el ratón o escribiendo, no te interrumpe.
- ⏱️ **Intervalos configurables**: Elige la frecuencia de movimiento (10s, 30s, 1 min, 2 min, 5 min) directamente desde el menú de bandeja.
- 🪟 **Widget flotante (opcional)**: ¿Prefieres un botón en pantalla? Activa un botón flotante tipo píldora, arrastrable y siempre visible.
- 🚀 **Inicio automático**: Se lanza automáticamente al iniciar sesión mediante el estándar XDG autostart.
- ⌨️ **Soporte CLI y atajo de teclado**: Controla el estado desde la terminal o asígnalo a un atajo global (p. ej. `Super + J`).

---

## 🚀 Instalación rápida

Clona el repositorio y ejecuta el instalador automatizado:

```bash
git clone https://github.com/blakpat/Linux.git
cd Linux/mouse-jiggler
./install.sh
```

*(O clona el repositorio dedicado `mouse-jiggler` si está alojado por separado)*

El instalador realiza automáticamente lo siguiente:
1. Instala las dependencias APT necesarias (`python3-gi`, `xdotool`, `gir1.2-ayatanaappindicator3-0.1`).
2. Despliega el ejecutable en `~/.local/bin/mouse-jiggler`.
3. Instala iconos vectoriales SVG en el directorio de temas del sistema.
4. Genera el lanzador `.desktop` y configura el inicio automático al iniciar sesión.
5. Lanza el indicador inmediatamente.

---

## 🖥️ Uso

### 1. Desde la interfaz gráfica
- Haz clic en el **icono del ratón** en tu panel / barra de tareas.
- Haz clic en **"Movimiento automático activo"** para alternar entre activo y en pausa.
- Haz clic en **"🎯 Mover ratón ahora (1 px)"** para provocar un movimiento manual al instante.
- Activa **"🪟 Mostrar botón flotante en pantalla"** si quieres un botón flotante visible en el escritorio.

### 2. Desde la terminal (CLI)

```bash
# Alternar estado ON / OFF
mouse-jiggler --toggle

# Mover 1 píxel inmediatamente
mouse-jiggler --move-now

# Comprobar el estado actual
mouse-jiggler --status

# Detener la aplicación en ejecución
mouse-jiggler --stop
```

### 3. Asignar un atajo de teclado global (Pop!_OS / Ubuntu)
1. Abre **Configuración** ➔ **Teclado** ➔ **Ver y personalizar atajos** ➔ **Atajos personalizados**.
2. Haz clic en **Añadir atajo (+)**:
   - **Nombre**: `Mouse Jiggler (Toggle)`
   - **Comando**: `mouse-jiggler --toggle`
   - **Atajo**: P. ej. `Super + J` o `Super + Shift + M`.

---

## 📋 Compatibilidad

| Sistema operativo | Soporte | Notas |
|---|---|---|
| **Pop!_OS (20.04 / 22.04 / COSMIC)** | ✅ 100% Nativo | Usa sesión X11 por defecto. |
| **Ubuntu 20.04 / 22.04 / 24.04** | ✅ Compatible | Sesión recomendada: **Ubuntu en Xorg** (X11). |
| **Linux Mint / Debian** | ✅ Compatible | Requiere un entorno de escritorio con soporte AppIndicator / Tray. |

> **Nota sobre Wayland**: En distribuciones que usan Wayland por defecto, las políticas de seguridad restringen que `xdotool` genere eventos sintéticos globales de ratón fuera de ventanas XWayland. En la pantalla de inicio de sesión, haz clic en el **icono de engranaje ⚙️** (esquina inferior derecha) y selecciona **"Ubuntu en Xorg"** para compatibilidad completa.

---

## 🗑️ Desinstalación

Para eliminar limpiamente la aplicación y todos los archivos de configuración asociados:

```bash
cd mouse-jiggler
./uninstall.sh
```

---

## 📄 Licencia

Este proyecto está bajo la [Licencia MIT](LICENSE).
