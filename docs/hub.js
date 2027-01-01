(() => {
  const REPO_API = "https://api.github.com/repos/blakpat/Linux/releases?per_page=30";

  const I18N = {
    en: {
      nav_catalog: "Projects",
      hub_title: "Open-source tools built for Linux.",
      hub_sub: "Native GTK4 desktop apps, daily productivity utilities, and Ubuntu administration scripts — lightweight, local-first, and documented in English and Spanish.",
      stat_projects: "Projects",
      stat_stack: "Native stack",
      stat_docs: "Docs & UI",
      flt_all: "All",
      flt_desktop: "Desktop apps",
      flt_utility: "Utilities",
      flt_sysadmin: "SysAdmin",
      cat_desktop: "Desktop",
      cat_utility: "Utility",
      cat_sysadmin: "SysAdmin",
      d_mirabox: "Native GTK4 controller for MiraBox HSV293S / Stream Dock 293S (15 keys). Scenes, drag-and-drop move/swap, .SDProfile import/export, sleep timer & auto-updater.",
      d_meetnote: "Dual-track meeting recorder (mic + system audio) with live VU meters, speaker attribution, SQLite library, and 100% offline faster-whisper transcription.",
      d_snaptext: "Wayland-native screen capture OCR powered by RapidOCR offline. Auto-copies text, saves searchable history, and lets you record a GNOME global shortcut.",
      d_tabby: "Enhanced start dashboard plugin for Tabby Terminal with collapsible categories, custom colors, visibility toggles, multi-language UI, and 1-click privacy blur.",
      d_jiggler: "Lightweight AppIndicator tray tool & floating pill widget with 1px micro-movements, smart idle detection, CLI flags, and autostart for Pop!_OS & Ubuntu.",
      d_himmelblau: "Interactive TUI and unattended (--auto) suite to join Ubuntu 22.04 / 24.04 / 25.10 workstations to Microsoft Entra ID with Windows Hello TPM 2.0 + PIN.",
      open_site: "Site →",
      open_repo: "GitHub →",
      copy: "Copy",
      copied: "Copied",
      footer_open: "Open Source",
    },
    es: {
      nav_catalog: "Proyectos",
      hub_title: "Herramientas open-source para Linux.",
      hub_sub: "Apps de escritorio nativas en GTK4, utilidades diarias y scripts de administración para Ubuntu — ligeras, locales y documentadas en español e inglés.",
      stat_projects: "Proyectos",
      stat_stack: "Stack nativo",
      stat_docs: "Docs y UI",
      flt_all: "Todos",
      flt_desktop: "Escritorio",
      flt_utility: "Utilidades",
      flt_sysadmin: "SysAdmin",
      cat_desktop: "Escritorio",
      cat_utility: "Utilidad",
      cat_sysadmin: "SysAdmin",
      d_mirabox: "Controlador nativo GTK4 para MiraBox HSV293S / Stream Dock 293S (15 teclas). Escenas, mover/intercambiar teclas, .SDProfile, reposo y auto-actualizador.",
      d_meetnote: "Grabadora dual-track de reuniones (mic + sistema) con medidores VU, separación de hablantes, biblioteca SQLite y transcripción offline con faster-whisper.",
      d_snaptext: "OCR nativo en Wayland con RapidOCR offline. Copia automática al portapapeles, historial buscable y atajos globales de GNOME desde la interfaz.",
      d_tabby: "Panel de inicio mejorado para Tabby Terminal con categorías desplegables, colores propios, visibilidad, multiidioma y modo privacidad en 1 clic.",
      d_jiggler: "Utilidad ligera AppIndicator y botón flotante con micro-movimientos de 1px, detección de inactividad, CLI e inicio automático para Pop!_OS y Ubuntu.",
      d_himmelblau: "Suite interactiva TUI y desatendida (--auto) para unir Ubuntu 22.04 / 24.04 / 25.10 a Microsoft Entra ID con Windows Hello TPM 2.0 + PIN.",
      open_site: "Web →",
      open_repo: "GitHub →",
      copy: "Copiar",
      copied: "Copiado",
      footer_open: "Código abierto",
    },
  };

  let currentLang = (navigator.language || "en").toLowerCase().startsWith("es") ? "es" : "en";

  function applyLang(lang) {
    currentLang = I18N[lang] ? lang : "en";
    document.documentElement.lang = currentLang;
    const dict = I18N[currentLang];
    document.querySelectorAll("[data-i18n]").forEach((el) => {
      const k = el.getAttribute("data-i18n");
      if (typeof dict[k] === "string") el.textContent = dict[k];
    });
    document.querySelectorAll(".lang-btn").forEach((btn) => {
      btn.classList.toggle("active", btn.getAttribute("data-lang") === currentLang);
    });
  }

  function applyFilter(filter) {
    const cards = document.querySelectorAll(".app-card");
    let visible = 0;
    cards.forEach((card) => {
      const match = filter === "all" || card.getAttribute("data-category") === filter;
      card.classList.toggle("hidden", !match);
      if (match) visible += 1;
    });
    const countEl = document.getElementById("hub-count");
    if (countEl) countEl.textContent = `${visible} / ${cards.length}`;
    document.querySelectorAll(".filter-pill").forEach((pill) => {
      pill.classList.toggle("active", pill.getAttribute("data-filter") === filter);
    });
  }

  async function loadLatestTags() {
    try {
      const res = await fetch(REPO_API, { headers: { Accept: "application/vnd.github+json" } });
      if (!res.ok) return;
      const releases = await res.json();
      const latest = {};
      for (const rel of releases) {
        if (rel.draft || rel.prerelease) continue;
        const tag = String(rel.tag_name || "");
        for (const p of ["mirabox-control", "meetnote", "snaptext", "tabby", "mouse-jiggler", "himmelblau"]) {
          if (!latest[p] && tag.startsWith(p)) latest[p] = rel;
        }
      }
      document.querySelectorAll("[data-rel-prefix]").forEach((el) => {
        const rel = latest[el.getAttribute("data-rel-prefix")];
        if (!rel) return;
        el.textContent = String(rel.tag_name || "").replace(/^.*-v/, "v");
      });
    } catch {
      // ignore network failure
    }
  }

  document.querySelectorAll(".lang-btn").forEach((btn) => {
    btn.addEventListener("click", () => applyLang(btn.getAttribute("data-lang")));
  });
  document.querySelectorAll(".filter-pill").forEach((pill) => {
    pill.addEventListener("click", () => applyFilter(pill.getAttribute("data-filter")));
  });
  document.querySelectorAll("[data-copy]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(btn.getAttribute("data-copy"));
        btn.textContent = I18N[currentLang].copied;
        setTimeout(() => { btn.textContent = I18N[currentLang].copy; }, 1400);
      } catch {
        // ignore clipboard denial
      }
    });
  });

  applyLang(currentLang);
  applyFilter("all");
  loadLatestTags();
})();
