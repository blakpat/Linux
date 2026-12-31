# ⚡ Tabby Connection Homepage Pro

**[🇺🇸 English](README.md) · [🇪🇸 Español](README.es.md)**

[![Tabby](https://img.shields.io/badge/Tabby%20Plugin-v1.3.0-blue?logo=terminal)](https://tabby.sh)
[![Linux](https://img.shields.io/badge/Platform-Linux%20%7C%20macOS%20%7C%20Windows-orange?logo=linux)](https://github.com/blakpat/Linux)
[![License: AGPL-3.0](https://img.shields.io/badge/License-AGPL--3.0-green.svg)](LICENSE)
[![Author](https://img.shields.io/badge/Author-blakpat-purple)](https://github.com/blakpat)

**Tabby Connection Homepage Pro** es un plugin mejorado de panel de inicio para [Tabby Terminal](https://tabby.sh) que reemplaza la pestaña en blanco por una **página de inicio limpia y visual** que organiza todas tus conexiones guardadas (SSH, Telnet, Serial, Docker, PowerShell, Bash, etc.).

Te permite gestionar fácilmente cientos de conexiones agrupadas en categorías, personalizarlas con colores propios, difuminar datos sensibles durante compartición de pantalla y conectarte a cualquier servidor con un solo clic.

---

## 📸 Vista previa

<p align="center">
  <img src="assets/dashboard-preview.png" alt="Vista previa del panel Tabby Connection Homepage Pro" width="100%"/>
</p>

*Panel interactivo con colores de categoría personalizados, modo de privacidad (difuminado) activo y soporte multiidioma.*

---

## ✨ Características y mejoras

A diferencia del plugin básico, esta versión añade funciones esenciales de productividad diaria:

- 📂 **Categorías desplegables**: Haz clic en el título de cualquier categoría (o su flecha) para contraerla o expandirla. Mantén el panel ordenado sin desplazamientos interminables. *El estado se recuerda automáticamente entre sesiones*.
- 🎨 **Colores personalizados por categoría**: Asigna colores de acento a cada grupo (p. ej. Rojo para *Producción*, Verde para *Desarrollo*, Azul para *Infraestructura*).
- 👁️ **Ocultar / mostrar categorías**: Oculta temporalmente los grupos que no necesitas sin borrar ningún perfil de conexión guardado.
- 🌐 **Selector multiidioma instantáneo**: Cambia el idioma de la página de inicio al vuelo (**Español**, Inglés, Francés, Alemán, Portugués, Italiano) con un botón opcional para sincronizar con el idioma global de Tabby.
- 🔒 **Modo privacidad en 1 clic (difuminado de datos)**: Botón dedicado en la barra superior (`👁️`) que difumina al instante nombres, IPs, hosts y usuarios. Ideal para compartir pantalla en Teams/Zoom, directos o capturas sin filtrar credenciales.
- 🖱️ **Cierre inteligente**: Los menús y paneles de configuración se cierran automáticamente al hacer clic fuera o al pulsar `Esc`.
- 🔍 **Búsqueda instantánea y conexión rápida**: Filtra tus conexiones en tiempo real escribiendo en el buscador; pulsa `Enter` para conectar inmediatamente.

---

## 🚀 Instalación en 1 minuto

Abre tu terminal y ejecuta:

```bash
git clone https://github.com/blakpat/Linux.git
cd Linux/tabby-connection-homepage-pro
./install.sh
```

El script se encarga de todo automáticamente:
1. Detecta tu instalación local de Tabby.
2. Hace una copia de seguridad de cualquier versión instalada previamente.
3. Despliega y registra el plugin.
4. Al terminar, **recarga Tabby pulsando `Ctrl + Shift + R`** (o reinicia Tabby).

> **Consejo (modo desarrollo / enlace simbólico)**: Si estás personalizando el código y quieres ver los cambios al instante:
> ```bash
> ./install.sh --link
> ```

---

## 🖥️ Cómo usarlo en Tabby

### 1. Abrir la página de inicio
En Tabby, haz clic en el botón **`+`** (Nueva pestaña) y selecciona **Homepage**, o pulsa el icono de inicio 🏠 en la barra de herramientas.

### 2. Contraer y expandir grupos
- Haz clic en cualquier **título de categoría** para alternar entre contraído y expandido.
- Tabby recordará tu disposición la próxima vez que abras la aplicación.

### 3. Personalizar colores y visibilidad
1. Haz clic en el botón **Categorías** (icono de paleta 🎨) en la cabecera superior.
2. Se abrirá el panel de personalización:
   - **Cambiar color**: Haz clic en el selector de color junto al nombre de cualquier categoría y elige tu color.
   - **Ocultar / mostrar**: Desmarca o marca la casilla junto a cada categoría.
   - **Botón "Mostrar todas"**: Restaura la visibilidad de todas las categorías ocultas.
   - **Botón "Restablecer colores"**: Devuelve todos los colores de categoría al blanco predeterminado.
3. Haz clic fuera del panel o pulsa `Esc` para cerrarlo.

### 4. Cambiar de idioma
1. Haz clic en el botón del globo 🌐 en la cabecera superior.
2. Selecciona tu idioma preferido (English, Español, Français, Deutsch, Português, Italiano).
3. Opcionalmente haz clic en *"Aplicar también al idioma de Tabby"* para configurar toda la interfaz de Tabby.

### 5. Lanzar conexiones
- **Clic**: Haz clic en cualquier tarjeta para iniciar la sesión.
- **Buscar**: Escribe en la barra de búsqueda y pulsa `Enter` para abrir el primer resultado.
- **Menú de tarjeta**: Haz clic en los tres puntos `⋮` de cualquier tarjeta para editar, duplicar o eliminar el perfil.

### 6. Modo privacidad (directos y capturas)
- Haz clic en el botón **Difuminar datos** (icono de ojo 👁️) en la cabecera superior.
- El botón se resalta en ámbar y todos los nombres, IPs, hosts y usuarios sensibles se difuminan al instante con la selección desactivada.
- Vuelve a pulsarlo para mostrar los datos. Tu preferencia se guarda entre reinicios.

---

## 🗑️ Desinstalación

Para eliminar limpiamente el plugin o restaurar tu versión anterior en cualquier momento:

```bash
cd Linux/tabby-connection-homepage-pro
./uninstall.sh
```

---

## 📄 Licencia

Distribuido bajo la [GNU Affero General Public License v3.0](LICENSE).  
Mantenido por [blakpat](https://github.com/blakpat).
