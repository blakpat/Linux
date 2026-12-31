# 🌌 Integración de Microsoft Entra ID (Azure AD) para Ubuntu con Himmelblau

**[🇺🇸 English](README.md) · [🇪🇸 Español](README.es.md)**

[![Ubuntu](https://img.shields.io/badge/Ubuntu-22.04%20%7C%2024.04%20%7C%2025.10-orange?logo=ubuntu)](https://ubuntu.com/)
[![Himmelblau](https://img.shields.io/badge/Himmelblau-v4.0.2-blue)](https://himmelblau-idm.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

Suite interactiva y lista para empresa para unir e integrar estaciones de trabajo Ubuntu Linux en **Microsoft Entra ID (Azure AD)** e Intune MDM mediante **[Himmelblau IDM](https://himmelblau-idm.org/)** (v4.0.2+).

---

## 📦 Scripts en este repositorio

| Script | Propósito |
| :--- | :--- |
| [`setup_himmelblau.sh`](setup_himmelblau.sh) | Orquestador todo-en-uno: dependencias, descarga de paquetes, configuración del sistema, PAM/NSS, Hello PIN y desinstalador seguro. |
| [`verify_installation.sh`](verify_installation.sh) | Herramienta independiente de diagnóstico y comprobación de estado para auditar demonios, PAM, NSSwitch, conectividad Entra ID y TPM. |

---

## ✨ Características

- 🖥️ **TUI interactiva**: Menús de diálogo intuitivos con `whiptail` / `ncurses` (navegación con flechas y Enter) y respaldo limpio en CLI.
- ⚡ **Automatización sin intervención**: Ejecuta despliegues desatendidos con `--auto` (ideal para scripts de Microsoft Intune, Ansible, Cloud-init o MDM).
- 🔑 **Autenticación moderna**:
  - Inicio de sesión directo en la pantalla de GDM / LightDM con credenciales corporativas de Entra ID.
  - **Windows Hello para Linux**: Inicio de sesión rápido con TPM 2.0 + PIN (`enable_hello = true`).
  - Single Sign-On (SSO) e integración OIDC.
- 🛡️ **Configuración resiliente**:
  - Resuelve automáticamente conflictos conocidos de **systemd `status=243/CREDENTIALS` en Himmelblau v4**.
  - Evita **bucles MFA (`AADSTS500121 DUPLICATE REQUEST`)** usando autenticación mediante código de dispositivo / QR.
  - Corrige advertencias de obsolescencia de **`pam_lastlog.so` en Ubuntu 24.04+**.
- 📁 **Integración PAM y NSS**:
  - Creación automática de `/home/<user>` en el primer inicio de sesión mediante `pam_mkhomedir`.
  - Resolución fluida de nombres mediante `/etc/nsswitch.conf`.
  - Configuración dual de sudoers: concede privilegios administrativos tanto al UPN completo como al nombre corto POSIX.
- 🚀 **Listo para desarrollo**:
  - Aprovisionamiento automático de par de claves SSH RSA 4096 y `~/.ssh/config` optimizado para **Azure DevOps** (`ssh.dev.azure.com`).
  - Accesos directos de escritorio para Microsoft 365 (`o365`).
- 🗑️ **Desinstalador seguro**: Mecanismo completo de reversión con copias de seguridad automáticas de `/etc/nsswitch.conf`.

---

## 🚀 Inicio rápido

### 1. Clonar o descargar el repositorio
```bash
git clone https://github.com/blakpat/Linux.git
cd Linux/entra-id-himmelblau
chmod +x setup_himmelblau.sh verify_installation.sh
```

### 2. Ejecutar de forma interactiva (menú TUI)
```bash
sudo ./setup_himmelblau.sh
```

<p align="center">
  <img src="docs/images/menu_main.png" alt="Menú principal de Himmelblau" width="850">
</p>

Sigue las indicaciones en pantalla:
1. Selecciona la acción deseada (Opción `1` para instalación completa).
2. Introduce tu dominio de Entra ID (p. ej. `tuempresa.com` o `tutenant.onmicrosoft.com`).

<p align="center">
  <img src="docs/images/menu_config.png" alt="Configuración de dominio Entra ID" width="850">
</p>

3. Introduce tu UPN corporativo (p. ej. `usuario@tuempresa.com`).
4. Elige si deseas conceder privilegios administrativos `sudo`.

---

## 🤖 Despliegue desatendido / automatizado (`--auto`)

Puedes pasar variables de entorno para instalaciones no interactivas (ideal para scripts Win32/Shell de Microsoft Intune, Cloud-init o pipelines CI/CD):

```bash
sudo DOMAIN="tuempresa.com" ENTRA_USER="admin@tuempresa.com" ./setup_himmelblau.sh --auto
```

Variables de entorno disponibles:
- `DOMAIN`: Dominio del tenant de Microsoft Entra ID (p. ej. `contoso.com`).
- `ENTRA_USER`: User Principal Name (UPN) a preconfigurar y autorizar.
- `HIMMELBLAU_VERSION`: Especifica la versión de Himmelblau (por defecto `4.0.2`).

---

## 📋 Compatibilidad

| Versión de SO | Modo de instalación | Versión de Himmelblau |
| :--- | :--- | :--- |
| **Ubuntu 22.04 LTS (Jammy)** | Paquetes oficiales .deb independientes | 4.0.2 (Estable) |
| **Ubuntu 24.04 LTS (Noble)** | Paquetes oficiales .deb independientes | 4.0.2 (Estable) |
| **Ubuntu 25.10 (Plucky)** | Repositorio APT Nightly oficial | Última / 4.x |

---

## 🔐 Primer inicio de sesión en Entra ID y flujo QR móvil

Cuando un usuario inicia sesión por primera vez en **Ubuntu Desktop (GDM)** o por consola virtual:

1. **Identificación del usuario**: Selecciona "¿No aparece en la lista?" o introduce el UPN corporativo (`usuario@tuempresa.com`) y su contraseña.
2. **Device Authorization Grant (DAG)**: Himmelblau muestra un código QR interactivo y un código de verificación de un solo uso.
3. **Aprobación MFA**: El usuario escanea el código QR con su móvil (Microsoft Authenticator / Cámara) o accede a `https://microsoft.com/devicelogin` e introduce el código.
4. **Registro de PIN TPM 2.0**: Tras aprobarlo, Himmelblau registra un **PIN de Windows Hello para Linux** (sellado en TPM 2.0) para un desbloqueo rápido sin contraseña/MFA en los siguientes inicios de sesión.
5. **Auto-aprovisionamiento**: PAM crea `/home/<user>` dinámicamente mediante `pam_mkhomedir`.

### 🖥️ Registro inicial en Ubuntu Desktop (GDM)
<p align="center">
  <img src="docs/images/ubuntu_gdm_login_qr.png" alt="Primer inicio de sesión en Ubuntu Desktop GDM con QR y PIN de Entra ID" width="880">
</p>

### 💻 Flujo de inicio de sesión en terminal / consola (TTY)
<p align="center">
  <img src="docs/images/login_qr_flow.png" alt="Autenticación por código QR y dispositivo de Microsoft Entra ID" width="880">
</p>

---

## 🔍 Verificación y diagnóstico

Ejecuta el script independiente de verificación en cualquier momento para auditar el estado del sistema:

```bash
sudo ./verify_installation.sh
```

<p align="center">
  <img src="docs/images/cli_verification.png" alt="Comprobación de estado y diagnóstico de Himmelblau" width="850">
</p>

La herramienta inspeccionará:
1. Servicios systemd (`himmelblaud`, `himmelblaud-tasks`, `himmelblaud-orchestrator`).
2. Ausencia de unidades heredadas residuales en `/etc/systemd/system/`.
3. Estado de conectividad con Entra ID (`aad-tool status`).
4. Estado de vinculación con el TPM de hardware (`aad-tool tpm`).
5. Módulos NSS en `/etc/nsswitch.conf`.
6. Sintaxis de configuración en `/etc/himmelblau/himmelblau.conf`.
7. Creación automática del directorio personal (`pam_mkhomedir.so`).
8. Prueba interactiva de resolución de usuario de Entra ID (`getent passwd`).

---

## 🛠️ Solución de problemas y casos reales

### 1. Error `status=243/CREDENTIALS` en `himmelblaud.service`
- **Síntoma**: `himmelblaud` falla al arrancar con `Failed to set up credentials: Protocol error`, o el inicio de sesión en GDM se queda colgado con un error PAM tras un largo tiempo de espera.
- **Causa raíz**: Unidades de servicio residuales en `/etc/systemd/system/himmelblaud*.service` (a menudo de instalaciones antiguas v2.x) que referencian `hsm-pin.enc` en lugar del estándar v4 `hsm-pin-nopcr.enc`.
- **Solución**:
  ```bash
  sudo rm -f /etc/systemd/system/himmelblaud*.service
  sudo systemctl daemon-reload
  sudo systemctl restart himmelblaud himmelblaud-tasks
  ```
  *(Nota: `setup_himmelblau.sh` realiza esta limpieza automáticamente).*

### 2. Error `AADSTS500121 DUPLICATE REQUEST` y `PAM_SYSTEM_ERR` durante MFA
- **Síntoma**: El usuario introduce su contraseña; aparece el aviso MFA en pantalla, pero al introducir el número lanza `PAM_SYSTEM_ERR` y el log muestra `ERROR MFA poll already in progress`.
- **Causa raíz**: El flujo interactivo experimental (`enable_experimental_mfa = true`) entra en conflicto con el ciclo de sondeo de GDM y las notificaciones push móviles.
- **Solución**: Configura `enable_experimental_mfa = false` en `/etc/himmelblau/himmelblau.conf`. Himmelblau mostrará un código QR y la URL de dispositivo (`microsoft.com/devicelogin`), permitiendo aprobar MFA sin problemas desde el móvil.

### 3. Falta el directorio `/home/` en el primer inicio de sesión
- **Síntoma**: La sesión no se abre o entra en una shell raíz vacía (`HOME=/`).
- **Solución**:
  ```bash
  sudo DEBIAN_FRONTEND=noninteractive pam-auth-update --package --enable mkhomedir
  ```

### 4. Windows Hello para Linux: gestión y recuperación de PIN
Cuando Windows Hello está activo (`enable_hello = true`):
- **Cambiar PIN voluntariamente**: Ejecuta `passwd` en una terminal; `pam_himmelblau` interceptará la petición y te pedirá verificación seguida del nuevo PIN de 6 o más dígitos.
- **PIN olvidado**: Introduce un PIN incorrecto 3 veces seguidas en la pantalla de bloqueo de GDM (`hello_pin_retry_count = 3`). Himmelblau invalidará el PIN en caché y solicitará una nueva reautenticación MFA de Entra ID, permitiendo registrar un PIN nuevo al instante.
- **Restablecimiento de PIN por administrador**:
  ```bash
  sudo aad-tool cache-clear
  sudo aad-tool auth-test --name usuario@tuempresa.com --force-reauth
  ```

### 5. Formato de usuario en GDM
En el gestor de pantalla (GDM / LightDM), introduce siempre el **UPN completo con dominio**:
```text
usuario@tuempresa.com
```

---

## 🗑️ Desinstalación segura

Para eliminar limpiamente Himmelblau y revertir todos los cambios:
```bash
sudo ./setup_himmelblau.sh
```
Selecciona **Opción 5: Desinstalar Himmelblau completamente**.

El desinstalador realizará:
1. Detención de todos los servicios.
2. Purga segura de todos los paquetes Debian relacionados.
3. Restauración de `/etc/nsswitch.conf` desde tu copia de seguridad previa a la instalación.
4. Copia de seguridad de `/etc/himmelblau` en `/root/` antes de limpiar.

---

## 📄 Licencia
Este proyecto es de código abierto y está disponible bajo la [Licencia MIT](LICENSE).
