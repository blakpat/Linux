(() => {
  const FALLBACK_VERSION = "0.6.18";
  const REPO_API = "https://api.github.com/repos/blakpat/Linux/releases?per_page=20";
  const RELEASES_URL = "https://github.com/blakpat/Linux/releases";
  const TAG_PREFIX = "mirabox-control-v";

  const I18N = {
    en: {
      nav_features: "Features",
      nav_screenshots: "Screenshots",
      nav_install: "Install",
      nav_compat: "Compatibility",
      hero_title: "Your MiraBox 293S, finally native on Ubuntu.",
      hero_lead: "A fast, open-source GTK4 + Libadwaita desktop app to configure all 15 physical keys on Wayland and X11 — no browser wrappers, no telemetry, MIT licensed.",
      cta_download: "Download .deb",
      cta_install: "Install guide",
      deck_hint: "Click any key",
      deck_asleep: "Sleeping · tap any key to wake",
      deck_awake: "Device awake",
      shots_title: "Built like a real GNOME app",
      shots_sub: "Follows Libadwaita 1.5 conventions: clean dark surfaces, native dialogs, instant settings, and zero clutter.",
      shot_main: "Main Workspace",
      shot_presets: "12 Presets",
      shot_settings: "Settings",
      shot_flow: "Sequence Editor",
      cap_main: "Scenes linked to desktop apps, centered 5×3 hardware deck, native inspector, and collapsible action library.",
      cap_presets: "12 ready-to-use public templates with 5×3 live previews and bundled transparent icons.",
      cap_settings: "Native Libadwaita preferences with instant apply, language selector, sleep timer, and auto-updater.",
      cap_flow: "Multi-step sequence editor supporting apps, commands, URLs, hotkeys, text, and delays.",
      feat_title: "Everything you need for daily workflows",
      feat_sub: "Designed specifically around the 15-key HSV293S hardware protocol on Linux.",
      f1_t: "Scenes, folders & drag-and-drop",
      f1_d: "Create unlimited scenes, nested folders, and pages. Drag actions straight onto any key, or drag between keys to move and swap them with live feedback and auto-switch by active app.",
      f2_t: ".json & .SDProfile import/export",
      f2_d: "Move scenes freely between Linux, Windows, and macOS profiles — preserving pages, nested folders, and embedded icons.",
      f3_t: "Quick actions & 12 presets",
      f3_d: "Predefined categories for Docker, OBS Studio, Git, and GNOME alongside 12 ready-to-use templates with bundled icons.",
      f4_t: "Sleep timer & boot logo",
      f4_d: "Schedule sleep in seconds or minutes per key or via inactivity auto-sleep. Wake on any physical tap, and restore your boot logo on close.",
      f5_t: "Full-bleed icons & EN/ES UI",
      f5_d: "Custom square logos cover keys edge-to-edge, transparent icons render cleanly, unassigned keys stay pure black, and UI switches between English and Spanish.",
      f6_t: "Wayland-first actions & auto-updater",
      f6_d: "Native PipeWire/wpctl audio, MPRIS D-Bus media controls, XDG Screenshot and RemoteDesktop portals on GNOME Wayland, plus full X11 support. Checks GitHub Releases on launch with SHA-256 verification.",
      inst_title: "Install in under a minute",
      inst_sub: "APT resolves desktop dependencies and configures the USB udev rule automatically.",
      tab_deb: "Debian package (.deb)",
      tab_src: "Build from source",
      copy: "Copy",
      copied: "Copied",
      note_checksum: "Download the package and checksum from",
      compat_title: "Supported systems & session matrix",
      compat_sub: "Transparent about what works out of the box and what depends on your desktop session.",
      tbl_os: "Operating Systems",
      col_os: "System",
      col_arch: "Arch",
      col_status: "Status",
      st_supported: "Supported",
      st_compat: "Compatible",
      st_source: "Source only",
      st_no: "Not supported",
      tbl_session: "Wayland vs X11",
      col_action: "Action",
      act_audio: "Audio (volume, mute, mic)",
      act_media: "Media (play, next, prev)",
      act_shot: "Interactive screenshot",
      act_keys: "Hotkeys & text",
      act_switch: "Auto-switch by app",
      val_xwayland: "XWayland only",
      val_full: "Full",
      footer_license: "MIT License",
      footer_more: "More Linux tools",
      latest_label: (v) => `Latest release: v${v}`,
      download_label: (v) => `Download .deb (v${v})`,
    },
    es: {
      nav_features: "Funciones",
      nav_screenshots: "Capturas",
      nav_install: "Instalación",
      nav_compat: "Compatibilidad",
      hero_title: "Tu MiraBox 293S, por fin nativo en Ubuntu.",
      hero_lead: "Una app de escritorio rápida y open-source en GTK4 + Libadwaita para configurar las 15 teclas físicas en Wayland y X11 — sin wrappers web, sin telemetría, licencia MIT.",
      cta_download: "Descargar .deb",
      cta_install: "Guía de instalación",
      deck_hint: "Pulsa cualquier tecla",
      deck_asleep: "En reposo · toca cualquier tecla",
      deck_awake: "Dispositivo encendido",
      shots_title: "Hecha como una app nativa de GNOME",
      shots_sub: "Sigue las guías de Libadwaita 1.5: tema oscuro limpio, diálogos nativos, ajustes instantáneos y cero relleno.",
      shot_main: "Ventana principal",
      shot_presets: "12 presets",
      shot_settings: "Ajustes",
      shot_flow: "Secuencias",
      cap_main: "Escenas vinculadas a aplicaciones, matriz 5×3 centrada, inspector nativo y biblioteca de acciones desplegable.",
      cap_presets: "12 plantillas públicas listas para usar con vista previa 5×3 e iconos transparentes incluidos.",
      cap_settings: "Preferencias nativas de Libadwaita con aplicación instantánea, idioma, temporizador de reposo y auto-actualizador.",
      cap_flow: "Editor de secuencias de varios pasos: apps, comandos, URLs, atajos, texto y pausas.",
      feat_title: "Todo lo necesario para tu día a día",
      feat_sub: "Diseñada específicamente alrededor del protocolo HSV293S de 15 teclas en Linux.",
      f1_t: "Escenas, carpetas y drag & drop",
      f1_d: "Crea escenas ilimitadas, carpetas anidadas y páginas. Arrastra acciones a cualquier tecla, o mueve e intercambia teclas entre sí con cambio automático por app.",
      f2_t: "Importar y exportar .json y .SDProfile",
      f2_d: "Mueve escenas entre Linux, Windows y macOS conservando páginas, carpetas anidadas e iconos embebidos.",
      f3_t: "Acciones rápidas y 12 presets",
      f3_d: "Categorías predefinidas para Docker, OBS Studio, Git y GNOME junto a 12 plantillas listas con iconos incluidos.",
      f4_t: "Temporizador de reposo y logo",
      f4_d: "Programa el reposo en segundos o minutos por tecla o por inactividad. Enciende al tocar cualquier tecla física y restaura el logo al cerrar.",
      f5_t: "Iconos a tecla completa y ES/EN",
      f5_d: "Los logos cuadrados cubren toda la tecla, los transparentes lucen limpios, las vacías quedan en negro puro y la interfaz soporta Español e Inglés.",
      f6_t: "Wayland nativo y auto-actualizador",
      f6_d: "Audio con PipeWire/wpctl, multimedia MPRIS D-Bus, portales XDG Screenshot y RemoteDesktop en Wayland y soporte completo en X11. Verifica SHA-256 en GitHub Releases.",
      inst_title: "Instálala en menos de un minuto",
      inst_sub: "APT resuelve las dependencias de escritorio y configura la regla USB udev automáticamente.",
      tab_deb: "Paquete Debian (.deb)",
      tab_src: "Compilar desde fuente",
      copy: "Copiar",
      copied: "Copiado",
      note_checksum: "Descarga el paquete y la firma desde",
      compat_title: "Sistemas soportados y matriz de sesión",
      compat_sub: "Transparencia total sobre qué funciona de serie y qué depende de tu sesión gráfica.",
      tbl_os: "Sistemas operativos",
      col_os: "Sistema",
      col_arch: "Arq.",
      col_status: "Estado",
      st_supported: "Soportado",
      st_compat: "Compatible",
      st_source: "Solo fuente",
      st_no: "No soportado",
      tbl_session: "Wayland vs X11",
      col_action: "Acción",
      act_audio: "Audio (volumen, mute, mic)",
      act_media: "Multimedia (play, sig., ant.)",
      act_shot: "Captura interactiva",
      act_keys: "Atajos y texto",
      act_switch: "Cambio por app activa",
      val_xwayland: "Solo XWayland",
      val_full: "Completo",
      footer_license: "Licencia MIT",
      footer_more: "Más herramientas Linux",
      latest_label: (v) => `Última versión: v${v}`,
      download_label: (v) => `Descargar .deb (v${v})`,
    },
  };

  const SHOTS = {
    main: { src: "assets/preview-main.png", cap: "cap_main" },
    presets: { src: "assets/preview-presets.png", cap: "cap_presets" },
    settings: { src: "assets/preview-settings.png", cap: "cap_settings" },
    flow: { src: "assets/preview-flow.png", cap: "cap_flow" },
  };

  const DECK_KEYS = [
    { label: "OBS", cls: "dk-violet", msg: "app:obs", svg: '<circle cx="12" cy="12" r="9" fill="none" stroke="currentColor" stroke-width="2"/><circle cx="12" cy="12" r="3" fill="currentColor"/>' },
    { label: "Play", cls: "dk-green", msg: "MPRIS PlayPause", svg: '<polygon points="7,5 19,12 7,19" fill="currentColor"/>' },
    { label: "Prev", cls: "dk-green", msg: "MPRIS Previous", svg: '<polygon points="19,5 9,12 19,19" fill="currentColor"/><rect x="6" y="5" width="2.5" height="14" fill="currentColor"/>' },
    { label: "Next", cls: "dk-green", msg: "MPRIS Next", svg: '<polygon points="5,5 15,12 5,19" fill="currentColor"/><rect x="16" y="5" width="2.5" height="14" fill="currentColor"/>' },
    { label: "Mute", cls: "dk-red", msg: "wpctl set-mute @DEFAULT_AUDIO_SINK@ toggle", svg: '<path d="M11 5L6 9H2v6h4l5 4V5z" fill="currentColor"/><line x1="22" y1="9" x2="16" y2="15" stroke="currentColor" stroke-width="2"/><line x1="16" y1="9" x2="22" y2="15" stroke="currentColor" stroke-width="2"/>' },
    { label: "Docker", cls: "dk-teal", msg: "docker ps", svg: '<rect x="3" y="4" width="18" height="6" rx="1.5" fill="none" stroke="currentColor" stroke-width="2"/><rect x="3" y="14" width="18" height="6" rx="1.5" fill="none" stroke="currentColor" stroke-width="2"/>' },
    { label: "Git", cls: "dk-amber", msg: "git status", svg: '<circle cx="6" cy="6" r="2.5" fill="none" stroke="currentColor" stroke-width="2"/><circle cx="18" cy="6" r="2.5" fill="none" stroke="currentColor" stroke-width="2"/><circle cx="6" cy="18" r="2.5" fill="none" stroke="currentColor" stroke-width="2"/><line x1="6" y1="8.5" x2="6" y2="15.5" stroke="currentColor" stroke-width="2"/><path d="M18 8.5c0 4-6 3.5-12 7" fill="none" stroke="currentColor" stroke-width="2"/>' },
    { label: "Shot", cls: "dk-blue", msg: "portal.Screenshot", svg: '<path d="M23 19a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4l2-3h6l2 3h4a2 2 0 0 1 2 2z" fill="none" stroke="currentColor" stroke-width="2"/><circle cx="12" cy="13" r="4" fill="none" stroke="currentColor" stroke-width="2"/>' },
    { label: "Lock", cls: "dk-amber", msg: "hotkey:Super+l", svg: '<rect x="5" y="11" width="14" height="10" rx="2" fill="none" stroke="currentColor" stroke-width="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4" fill="none" stroke="currentColor" stroke-width="2"/>' },
    { label: "", cls: "empty", msg: "empty", svg: "" },
    { label: "Vol −", cls: "dk-blue", msg: "wpctl set-volume 5%-", svg: '<path d="M11 5L6 9H2v6h4l5 4V5z" fill="currentColor"/><line x1="16" y1="12" x2="21" y2="12" stroke="currentColor" stroke-width="2"/>' },
    { label: "Vol +", cls: "dk-blue", msg: "wpctl set-volume 5%+", svg: '<path d="M11 5L6 9H2v6h4l5 4V5z" fill="currentColor"/><line x1="18.5" y1="9.5" x2="18.5" y2="14.5" stroke="currentColor" stroke-width="2"/><line x1="16" y1="12" x2="21" y2="12" stroke="currentColor" stroke-width="2"/>' },
    { label: "Folder", cls: "dk-blue", msg: "open folder", svg: '<path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z" fill="none" stroke="currentColor" stroke-width="2"/>' },
    { label: "Mic", cls: "dk-red", msg: "mic mute", svg: '<rect x="9" y="2" width="6" height="11" rx="3" fill="none" stroke="currentColor" stroke-width="2"/><path d="M5 10v2a7 7 0 0 0 14 0v-2" fill="none" stroke="currentColor" stroke-width="2"/><line x1="12" y1="19" x2="12" y2="22" stroke="currentColor" stroke-width="2"/>' },
    { label: "Sleep", cls: "dk-violet", msg: "sleep:toggle", svg: '<path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z" fill="none" stroke="currentColor" stroke-width="2"/>' },
  ];

  let currentLang = (navigator.language || "en").toLowerCase().startsWith("es") ? "es" : "en";
  let currentVersion = FALLBACK_VERSION;
  let currentShot = "main";
  let deckAsleep = false;

  const deckGrid = document.getElementById("deck-grid");
  const deckStatus = document.getElementById("deck-status");

  function buildDeck() {
    if (!deckGrid) return;
    deckGrid.innerHTML = "";
    DECK_KEYS.forEach((k, idx) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = `deck-key ${k.cls}`;
      btn.setAttribute("aria-label", k.label || `Key ${idx + 1}`);
      if (k.svg) btn.innerHTML = `<svg viewBox="0 0 24 24">${k.svg}</svg><span>${k.label}</span>`;
      btn.addEventListener("click", () => {
        if (deckAsleep) {
          deckAsleep = false;
          document.querySelectorAll(".deck-key").forEach((el) => el.classList.remove("asleep"));
          deckStatus.textContent = I18N[currentLang].deck_awake;
          return;
        }
        btn.classList.remove("pressed");
        void btn.offsetWidth;
        btn.classList.add("pressed");
        setTimeout(() => btn.classList.remove("pressed"), 220);

        if (k.msg === "sleep:toggle") {
          deckAsleep = true;
          document.querySelectorAll(".deck-key").forEach((el) => el.classList.add("asleep"));
          deckStatus.textContent = I18N[currentLang].deck_asleep;
        } else if (k.msg === "empty") {
          deckStatus.textContent = `Key ${idx + 1} · black`;
        } else {
          deckStatus.textContent = k.msg;
        }
      });
      deckGrid.appendChild(btn);
    });
  }

  function applyLang(lang) {
    currentLang = I18N[lang] ? lang : "en";
    document.documentElement.lang = currentLang;
    const dict = I18N[currentLang];
    document.querySelectorAll("[data-i18n]").forEach((el) => {
      const key = el.getAttribute("data-i18n");
      if (typeof dict[key] === "string") el.textContent = dict[key];
    });
    document.querySelectorAll(".lang-btn").forEach((btn) => {
      btn.classList.toggle("active", btn.getAttribute("data-lang") === currentLang);
    });
    updateVersionStrings(currentVersion);
    setShot(currentShot);
  }

  function updateVersionStrings(ver, debUrl) {
    currentVersion = ver;
    const dict = I18N[currentLang];
    const pillText = document.getElementById("release-pill-text");
    const dlLabel = document.getElementById("download-deb-label");
    const dlBtn = document.getElementById("download-deb-btn");
    const cmdDeb = document.getElementById("cmd-deb");
    const cmdSrc = document.getElementById("cmd-src");
    if (pillText) pillText.textContent = dict.latest_label(ver);
    if (dlLabel) dlLabel.textContent = dict.download_label(ver);
    if (dlBtn && debUrl) dlBtn.href = debUrl;
    if (cmdDeb) {
      cmdDeb.textContent = cmdDeb.textContent.replace(/mirabox-control_[\d.]+_amd64\.deb/g, `mirabox-control_${ver}_amd64.deb`);
    }
    if (cmdSrc) {
      cmdSrc.textContent = cmdSrc.textContent.replace(/mirabox-control_[\d.]+_amd64\.deb/g, `mirabox-control_${ver}_amd64.deb`);
    }
  }

  function setShot(key) {
    if (!SHOTS[key]) return;
    currentShot = key;
    const img = document.getElementById("shot-img");
    const cap = document.getElementById("shot-caption");
    if (img) {
      img.style.opacity = "0.55";
      img.src = SHOTS[key].src;
      img.onload = () => { img.style.opacity = "1"; };
    }
    if (cap) cap.textContent = I18N[currentLang][SHOTS[key].cap];
    document.querySelectorAll(".shot-tab").forEach((tab) => {
      const active = tab.getAttribute("data-shot") === key;
      tab.classList.toggle("active", active);
      tab.setAttribute("aria-selected", String(active));
    });
  }

  async function fetchLatestRelease() {
    updateVersionStrings(FALLBACK_VERSION, RELEASES_URL);
    try {
      const res = await fetch(REPO_API, { headers: { Accept: "application/vnd.github+json" } });
      if (!res.ok) return;
      const list = await res.json();
      const rel = list.find((r) => !r.draft && !r.prerelease && String(r.tag_name || "").startsWith(TAG_PREFIX));
      if (!rel) return;
      const ver = rel.tag_name.slice(TAG_PREFIX.length);
      const debAsset = (rel.assets || []).find((a) => String(a.name || "").endsWith(".deb"));
      const pill = document.getElementById("release-pill");
      if (pill && rel.html_url) pill.href = rel.html_url;
      updateVersionStrings(ver, debAsset ? debAsset.browser_download_url : rel.html_url);
    } catch {
      // Keep fallback version & releases link cleanly
    }
  }

  // Event wiring
  document.querySelectorAll(".lang-btn").forEach((btn) => {
    btn.addEventListener("click", () => applyLang(btn.getAttribute("data-lang")));
  });
  document.querySelectorAll(".shot-tab").forEach((tab) => {
    tab.addEventListener("click", () => setShot(tab.getAttribute("data-shot")));
  });
  document.querySelectorAll(".install-tab").forEach((tab) => {
    tab.addEventListener("click", () => {
      const target = tab.getAttribute("data-install");
      document.querySelectorAll(".install-tab").forEach((t) => {
        const active = t === tab;
        t.classList.toggle("active", active);
        t.setAttribute("aria-selected", String(active));
      });
      document.getElementById("panel-deb").classList.toggle("hidden", target !== "deb");
      document.getElementById("panel-src").classList.toggle("hidden", target !== "src");
    });
  });
  document.querySelectorAll(".copy-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const el = document.getElementById(btn.getAttribute("data-copy"));
      if (!el) return;
      try {
        await navigator.clipboard.writeText(el.textContent);
        btn.textContent = I18N[currentLang].copied;
        setTimeout(() => { btn.textContent = I18N[currentLang].copy; }, 1600);
      } catch {
        // ignore clipboard denial
      }
    });
  });

  buildDeck();
  applyLang(currentLang);
  fetchLatestRelease();
})();
