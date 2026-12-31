"""Automated tests for SnapText core modules (OCR, storage, config, shortcuts)."""

from __future__ import annotations

import sys
from pathlib import Path

import gi

gi.require_version("Gdk", "4.0")
from gi.repository import Gdk
from PIL import Image, ImageDraw, ImageFont

PROJECT_SRC = Path(__file__).resolve().parents[1] / "src"
if str(PROJECT_SRC) not in sys.path:
    sys.path.insert(0, str(PROJECT_SRC))

from snaptext import shortcuts
from snaptext.config import AppConfig, ConfigManager, detect_screenshots_dir
from snaptext.ocr import (
    OcrEngine,
    clean_whitespace,
    extract_emails,
    extract_urls,
    format_extracted_text,
    join_paragraph_lines,
)
from snaptext.storage import HistoryStore

FONT_PATH = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"


def _make_text_image(path: Path, lines: list[str], size: tuple[int, int] = (1000, 260)) -> Path:
    img = Image.new("RGB", size, color="white")
    draw = ImageDraw.Draw(img)
    font = ImageFont.truetype(FONT_PATH, 34, layout_engine=ImageFont.Layout.BASIC)
    y = 30
    for line in lines:
        draw.text((32, y), line, fill="black", font=font)
        y += 58
    img.save(path, format="PNG")
    return path


def test_text_helpers_urls_emails_and_paragraphs() -> None:
    sample = "  Primera   línea  \n  con infor-\nmación útil.  \n\n\nVisita https://example.com/docs, o www.snaptext.dev.\nContacto: info@snaptext.dev  "
    cleaned = clean_whitespace(sample)
    assert "  " not in cleaned
    assert "\n\n\n" not in cleaned

    joined = join_paragraph_lines(sample)
    assert "Primera línea con información útil." in joined
    assert "\n\n" in joined

    urls = extract_urls(sample)
    assert "https://example.com/docs" in urls
    assert "https://www.snaptext.dev" in urls

    emails = extract_emails(sample)
    assert emails == ["info@snaptext.dev"]

    assert format_extracted_text("a\nb", join_lines=True) == "a b"
    assert format_extracted_text("a   b\n  c  ", join_lines=False, strip_whitespace=True) == "a b\nc"


def test_real_ocr_spanish_english_urls_emails(tmp_path: Path) -> None:
    img_path = _make_text_image(
        tmp_path / "spanish_test.png",
        [
            "¡Hola! ¿Cómo estás? Niño, acción, pingüino.",
            "Quick brown fox jumps over the lazy dog.",
            "Visita https://example.com/docs o info@snaptext.dev",
        ],
    )
    engine = OcrEngine()
    res = engine.extract_text(img_path, language="latin")

    assert res.confidence > 0.85
    assert res.line_count >= 3
    assert "Hola" in res.formatted_text
    assert "Cómo" in res.formatted_text
    assert "Niño" in res.formatted_text
    assert "acción" in res.formatted_text
    assert "pingüino" in res.formatted_text
    assert "Quick brown fox" in res.formatted_text
    assert "https://example.com/docs" in res.urls
    assert "info@snaptext.dev" in res.emails


def test_history_store_crud_and_cleanup(tmp_path: Path) -> None:
    img_a = _make_text_image(tmp_path / "a.png", ["Alpha note"], size=(400, 120))
    img_b = _make_text_image(tmp_path / "b.png", ["Beta receipt"], size=(400, 120))

    store = HistoryStore(db_path=tmp_path / "history.db", captures_dir=tmp_path / "caps")
    rec_a = store.add_capture(img_a, "Alpha note", source="portal", language="latin", confidence=0.95)
    rec_b = store.add_capture(img_b, "Beta receipt", source="file", language="en", confidence=0.91)

    assert Path(rec_a.image_path).is_file()
    assert Path(rec_b.image_path).is_file()

    all_recs = store.list_captures()
    assert [r.id for r in all_recs] == [rec_b.id, rec_a.id]

    searched = store.list_captures(query="Alpha")
    assert [r.id for r in searched] == [rec_a.id]

    updated = store.update_text(rec_a.id, "Alpha edited text")
    assert updated is not None and updated.edited_text == "Alpha edited text"
    assert updated.char_count == len("Alpha edited text")

    pinned = store.toggle_pin(rec_a.id)
    assert pinned is not None and pinned.pinned is True
    assert [r.id for r in store.list_captures(pinned_only=True)] == [rec_a.id]

    # Pinned record should appear first in default listing
    assert store.list_captures()[0].id == rec_a.id

    removed = store.clear_unpinned()
    assert removed == 1
    assert not Path(rec_b.image_path).exists()
    assert Path(rec_a.image_path).is_file()

    assert store.delete_capture(rec_a.id) is True
    assert not Path(rec_a.image_path).exists()
    assert store.list_captures() == []


def test_config_defaults_save_and_reload(tmp_path: Path) -> None:
    cfg_path = tmp_path / "settings.json"
    mgr = ConfigManager(settings_path=cfg_path)
    assert mgr.config.auto_copy is True
    assert mgr.config.ocr_language == "latin"
    assert isinstance(detect_screenshots_dir(), str)

    mgr.update(ocr_language="en", join_lines=True, max_history=50)
    reloaded = ConfigManager(settings_path=cfg_path).config
    assert reloaded.ocr_language == "en"
    assert reloaded.join_lines is True
    assert reloaded.max_history == 50

    # Invalid values gracefully fall back to defaults
    fallback = AppConfig.from_dict({"ocr_language": "invalid", "max_history": "bad"})
    assert fallback.ocr_language == "latin"
    assert fallback.max_history == 200


def test_shortcut_conversion_and_formatting() -> None:
    # Read-only capability check (must NOT modify user keybindings)
    assert shortcuts.is_gnome_shortcut_supported() is True

    accel, err = shortcuts.gdk_event_to_gnome_accel(
        Gdk.KEY_T,
        Gdk.ModifierType.SUPER_MASK | Gdk.ModifierType.SHIFT_MASK,
    )
    assert err is None
    assert accel == "<Super><Shift>t"
    assert shortcuts.format_accel_label(accel) == "Super + Shift + T"

    accel2, err2 = shortcuts.gdk_event_to_gnome_accel(
        Gdk.KEY_o,
        Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.ALT_MASK,
    )
    assert err2 is None
    assert accel2 == "<Control><Alt>o"
    assert shortcuts.format_accel_label(accel2) == "Ctrl + Alt + O"

    # Pure modifier key -> keep waiting
    assert shortcuts.gdk_event_to_gnome_accel(Gdk.KEY_Shift_L, Gdk.ModifierType(0)) == (None, None)

    # Escape -> cancel
    assert shortcuts.gdk_event_to_gnome_accel(Gdk.KEY_Escape, Gdk.ModifierType(0)) == (None, "cancel")

    # Bare key without modifier -> rejected
    bare_accel, bare_err = shortcuts.gdk_event_to_gnome_accel(Gdk.KEY_a, Gdk.ModifierType(0))
    assert bare_accel is None and bare_err is not None

    # Bare Print key -> rejected with helpful hint
    prt_accel, prt_err = shortcuts.gdk_event_to_gnome_accel(Gdk.KEY_Print, Gdk.ModifierType(0))
    assert prt_accel is None and prt_err is not None


def test_ocr_works_under_comma_decimal_locale(tmp_path: Path) -> None:
    import locale
    import subprocess
    import sys

    p = tmp_path / "locale_test.png"
    subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "from PIL import Image, ImageDraw, ImageFont; "
                "img = Image.new('RGB', (600, 120), 'white'); "
                "d = ImageDraw.Draw(img); "
                "f = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 34); "
                "d.text((24, 38), 'Prueba OCR español 2026', fill='black', font=f); "
                f"img.save({str(p)!r})"
            ),
        ],
        check=True,
    )

    prev = locale.setlocale(locale.LC_NUMERIC)
    try:
        try:
            locale.setlocale(locale.LC_ALL, "es_ES.UTF-8")
        except locale.Error:
            return  # locale not installed on this runner

        res = OcrEngine().extract_text(p, language="latin")
        assert "Prueba" in res.formatted_text
        assert res.confidence > 0.85
    finally:
        locale.setlocale(locale.LC_NUMERIC, prev)
