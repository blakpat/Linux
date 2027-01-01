(() => {
  const REPO_API = "https://api.github.com/repos/blakpat/Linux/releases?per_page=30";

  const I18N = {
    en: {
      nav_projects: "All projects",
      hub_pill: "6 open-source Linux projects",
      hub_title: "Native desktop apps & automation for Linux.",
      hub_sub: "Practical, lightweight open-source tools built for Ubuntu and Pop!_OS — from GTK4 + Libadwaita desktop apps to endpoint administration scripts.",
      feat_badge: "Featured · Dedicated site",
      feat_desc: "Native GTK4 + Libadwaita 1.5 controller for the MiraBox HSV293S / Stream Dock 293S (5548:6670) on Ubuntu 24.04 (Wayland & X11). Scenes, drag-and-drop move/swap, .SDProfile import/export, sleep timer, EN/ES UI, and GitHub Releases auto-updater.",
      feat_open: "Open project page →",
      feat_dl: "Download .deb",
      grid_title: "More tools in this repository",
      grid_sub: "Every project ships with documentation in English and Spanish.",
      p_meetnote: "Dual-track meeting recorder (microphone + system audio) with live VU meters, speaker attribution, and 100% offline transcription via faster-whisper.",
      p_snaptext: "Wayland-native screen capture OCR using RapidOCR offline. Auto-copies extracted text, keeps a searchable SQLite history, and registers GNOME global shortcuts.",
      p_tabby: "Enhanced start dashboard plugin for Tabby Terminal with collapsible categories, custom colors, visibility toggles, multi-language UI, and 1-click privacy blur.",
      p_jiggler: "Lightweight AppIndicator tray tool and optional floating pill widget with imperceptible 1px micro-movements, smart idle detection, CLI flags, and autostart.",
      p_himmelblau: "Automated TUI and unattended (--auto) integration to join Ubuntu 22.04 / 24.04 / 25.10 workstations to Microsoft Entra ID with TPM 2.0 + PIN login.",
      view_docs: "View project →",
      footer_license: "Open Source",
    },
    es: {
      nav_projects: "Todos los proyectos",
      hub_pill: "6 proyectos open-source para Linux",
      hub_title: "Apps nativas y automatización para Linux.",
      hub_sub: "Herramientas prácticas y ligeras para Ubuntu y Pop!_OS: desde apps de escritorio GTK4 + Libadwaita hasta scripts de administración de endpoints.",
      feat_badge: "Destacado · Página dedicada",
      feat_desc: "Controlador nativo GTK4 + Libadwaita 1.5 para MiraBox HSV293S / Stream Dock 293S (5548:6670) en Ubuntu 24.04 (Wayland y X11). Escenas, mover/intercambiar teclas, importar/exportar .SDProfile, temporizador de reposo, ES/EN y auto-actualizador.",
      feat_open: "Abrir página del proyecto →",
      feat_dl: "Descargar .deb",
      grid_title: "Más herramientas en este repositorio",
      grid_sub: "Cada proyecto incluye documentación en español e inglés.",
      p_meetnote: "Grabadora dual-track de reuniones (micrófono + sistema) con medidores VU, separación de hablantes y transcripción 100% offline con faster-whisper.",
      p_snaptext: "OCR nativo en Wayland con RapidOCR offline. Copia automática al portapapeles, historial SQLite buscable y atajos globales de GNOME.",
      p_tabby: "Panel de inicio mejorado para Tabby Terminal con categorías desplegables, colores propios, visibilidad, multiidioma y modo privacidad en 1 clic.",
      p_jiggler: "Utilidad ligera AppIndicator y botón flotante opcional con micro-movimientos de 1px, detección inteligente de inactividad, CLI e inicio automático.",
      p_himmelblau: "Suite interactiva TUI y desatendida (--auto) para unir Ubuntu 22.04 / 24.04 / 25.10 a Microsoft Entra ID con TPM 2.0 + PIN.",
      view_docs: "Ver proyecto →",
      footer_license: "Código abierto",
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

  async function loadLatestTags() {
    try {
      const res = await fetch(REPO_API, { headers: { Accept: "application/vnd.github+json" } });
      if (!res.ok) return;
      const releases = await res.json();
      const latestByPrefix = {};
      for (const rel of releases) {
        if (rel.draft || rel.prerelease) continue;
        const tag = String(rel.tag_name || "");
        for (const p of ["mirabox-control", "meetnote", "snaptext", "tabby", "mouse-jiggler", "himmelblau"]) {
          if (!latestByPrefix[p] && tag.startsWith(p)) {
            latestByPrefix[p] = rel;
          }
        }
      }
      if (latestByPrefix["mirabox-control"]) {
        const mr = latestByPrefix["mirabox-control"];
        const deb = (mr.assets || []).find((a) => String(a.name || "").endsWith(".deb"));
        const btn = document.getElementById("feat-deb-btn");
        if (btn && deb) btn.href = deb.browser_download_url;
      }
      document.querySelectorAll("[data-rel-prefix]").forEach((el) => {
        const prefix = el.getAttribute("data-rel-prefix");
        const rel = latestByPrefix[prefix];
        if (!rel) return;
        const ver = String(rel.tag_name || "").replace(/^.*-v/, "v");
        el.textContent = ver;
      });
    } catch {
      // leave blank gracefully
    }
  }

  document.querySelectorAll(".lang-btn").forEach((btn) => {
    btn.addEventListener("click", () => applyLang(btn.getAttribute("data-lang")));
  });

  applyLang(currentLang);
  loadLatestTags();
})();
