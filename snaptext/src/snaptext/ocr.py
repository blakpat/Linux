"""Offline OCR engine powered by RapidOCR + ONNX Runtime."""

from __future__ import annotations

import locale
import re
import statistics
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageOps

_URL_RE = re.compile(
    r"(?:https?://|www\.)[^\s<>\"')\]}]+",
    re.IGNORECASE,
)
_EMAIL_RE = re.compile(
    r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}",
)
_MULTI_SPACE_RE = re.compile(r"[ \t\u00a0]+")
_MULTI_NEWLINE_RE = re.compile(r"\n{3,}")


@dataclass
class OcrResult:
    raw_text: str
    formatted_text: str
    confidence: float
    line_count: int
    language: str
    duration_ms: int
    urls: list[str] = field(default_factory=list)
    emails: list[str] = field(default_factory=list)


def clean_whitespace(text: str) -> str:
    """Normalize horizontal whitespace and collapse excessive blank lines."""
    if not text:
        return ""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = [_MULTI_SPACE_RE.sub(" ", line).strip() for line in text.split("\n")]
    joined = "\n".join(lines)
    joined = _MULTI_NEWLINE_RE.sub("\n\n", joined)
    return joined.strip()


def join_paragraph_lines(text: str) -> str:
    """Join single line breaks into readable paragraphs while preserving blank-line breaks."""
    if not text:
        return ""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    paragraphs: list[str] = []
    current: list[str] = []

    for raw_line in text.split("\n"):
        line = _MULTI_SPACE_RE.sub(" ", raw_line).strip()
        if not line:
            if current:
                paragraphs.append(_merge_wrapped_lines(current))
                current = []
            continue
        current.append(line)

    if current:
        paragraphs.append(_merge_wrapped_lines(current))

    return "\n\n".join(paragraphs).strip()


def _merge_wrapped_lines(lines: list[str]) -> str:
    parts: list[str] = []
    for line in lines:
        if not parts:
            parts.append(line)
            continue
        prev = parts[-1]
        # Rejoin words hyphenated across a line break (e.g., "infor-" + "mación").
        if prev.endswith("-") and len(prev) > 1 and prev[-2].isalpha() and line[0].islower():
            parts[-1] = prev[:-1] + line
        else:
            parts.append(line)
    return " ".join(parts)


def format_extracted_text(
    text: str,
    join_lines: bool = False,
    strip_whitespace: bool = True,
) -> str:
    if not text:
        return ""
    if join_lines:
        return join_paragraph_lines(text)
    if strip_whitespace:
        return clean_whitespace(text)
    return text.replace("\r\n", "\n").replace("\r", "\n").strip()


def _strip_trailing_punct(url: str) -> str:
    return url.rstrip(".,;:!?\"')]>}")


def extract_urls(text: str) -> list[str]:
    seen: set[str] = set()
    urls: list[str] = []
    for match in _URL_RE.findall(text or ""):
        cleaned = _strip_trailing_punct(match)
        if not cleaned:
            continue
        normalized = cleaned if cleaned.lower().startswith(("http://", "https://")) else f"https://{cleaned}"
        if normalized not in seen:
            seen.add(normalized)
            urls.append(normalized)
    return urls


def extract_emails(text: str) -> list[str]:
    seen: set[str] = set()
    emails: list[str] = []
    for match in _EMAIL_RE.findall(text or ""):
        lower = match.lower()
        if lower not in seen:
            seen.add(lower)
            emails.append(match)
    return emails


def _reconstruct_reading_order(boxes: Any, txts: Any) -> str:
    """Group bounding boxes into visual lines and sort top-to-bottom, left-to-right."""
    if not txts:
        return ""

    txt_list = [str(t) for t in txts]
    if boxes is None or len(boxes) != len(txt_list):
        return "\n".join(txt_list)

    items: list[dict[str, float | str]] = []
    heights: list[float] = []
    for box, text in zip(boxes, txt_list):
        pts = np.asarray(box, dtype=float)
        xs = pts[:, 0]
        ys = pts[:, 1]
        y_top = float(np.min(ys))
        y_bottom = float(np.max(ys))
        height = max(1.0, y_bottom - y_top)
        heights.append(height)
        items.append(
            {
                "x_left": float(np.min(xs)),
                "x_right": float(np.max(xs)),
                "y_top": y_top,
                "y_bottom": y_bottom,
                "y_center": (y_top + y_bottom) / 2.0,
                "height": height,
                "text": text,
            }
        )

    if not items:
        return ""

    median_h = float(statistics.median(heights)) if heights else 16.0
    row_threshold = max(4.0, 0.55 * median_h)

    items.sort(key=lambda item: (float(item["y_center"]), float(item["x_left"])))

    rows: list[list[dict[str, float | str]]] = []
    row_centers: list[float] = []

    for item in items:
        yc = float(item["y_center"])
        placed = False
        if rows:
            if abs(yc - row_centers[-1]) <= row_threshold:
                rows[-1].append(item)
                row_centers[-1] = sum(float(i["y_center"]) for i in rows[-1]) / len(rows[-1])
                placed = True
        if not placed:
            rows.append([item])
            row_centers.append(yc)

    row_metrics: list[tuple[float, float, str]] = []
    for row in rows:
        row.sort(key=lambda item: float(item["x_left"]))
        row_text = " ".join(str(item["text"]).strip() for item in row if str(item["text"]).strip())
        if not row_text:
            continue
        y_top = min(float(item["y_top"]) for item in row)
        y_bottom = max(float(item["y_bottom"]) for item in row)
        row_metrics.append((y_top, y_bottom, row_text))

    if not row_metrics:
        return ""

    output_lines: list[str] = []
    prev_bottom: float | None = None
    para_gap = 1.7 * median_h

    for y_top, y_bottom, row_text in row_metrics:
        if prev_bottom is not None and (y_top - prev_bottom) > para_gap:
            output_lines.append("")
        output_lines.append(row_text)
        prev_bottom = y_bottom

    return "\n".join(output_lines)


def _build_engine_params(language: str) -> list[dict[str, Any]]:
    """Return candidate RapidOCR 3.x parameter dicts in priority order."""
    from rapidocr import LangRec, ModelType, OCRVersion

    if language == "latin":
        return [
            {
                "Rec.lang_type": LangRec.LATIN,
                "Rec.ocr_version": OCRVersion.PPOCRV5,
                "Rec.model_type": ModelType.MOBILE,
            },
            {
                "Rec.lang_type": LangRec.LATIN,
                "Rec.ocr_version": OCRVersion.PPOCRV4,
                "Rec.model_type": ModelType.MOBILE,
            },
            {
                "Rec.lang_type": LangRec.EN,
                "Rec.ocr_version": OCRVersion.PPOCRV5,
                "Rec.model_type": ModelType.MOBILE,
            },
        ]

    if language == "en":
        return [
            {
                "Rec.lang_type": LangRec.EN,
                "Rec.ocr_version": OCRVersion.PPOCRV5,
                "Rec.model_type": ModelType.MOBILE,
            },
            {},
        ]

    # Default / Chinese + English
    return [
        {
            "Rec.lang_type": LangRec.CH,
            "Rec.ocr_version": OCRVersion.PPOCRV5,
            "Rec.model_type": ModelType.MOBILE,
        },
        {},
    ]


def _load_image_for_ocr(image_path: str | Path) -> np.ndarray:
    """Load an image into RGB numpy array with white compositing for transparency."""
    with Image.open(image_path) as img:
        img = ImageOps.exif_transpose(img)
        if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
            rgba = img.convert("RGBA")
            background = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
            rgb = Image.alpha_composite(background, rgba).convert("RGB")
        else:
            rgb = img.convert("RGB")
        return np.asarray(rgb)


class OcrEngine:
    """Thread-safe lazy RapidOCR engine cache."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._engines: dict[str, Any] = {}

    def _get_engine(self, language: str) -> Any:
        lang = language if language in {"latin", "en", "ch"} else "latin"
        with self._lock:
            cached = self._engines.get(lang)
            if cached is not None:
                return cached

            try:
                locale.setlocale(locale.LC_NUMERIC, "C")
            except locale.Error:
                pass

            from rapidocr import RapidOCR

            last_err: Exception | None = None
            for params in _build_engine_params(lang):
                try:
                    engine = RapidOCR(params=params) if params else RapidOCR()
                    self._engines[lang] = engine
                    return engine
                except Exception as exc:
                    last_err = exc
            if last_err is not None:
                raise last_err
            raise RuntimeError(f"Could not initialize RapidOCR for language '{lang}'")

    def extract_text(
        self,
        image_path: str | Path,
        *,
        language: str = "latin",
        join_lines: bool = False,
        strip_whitespace: bool = True,
    ) -> OcrResult:
        started = time.perf_counter()
        image_array = _load_image_for_ocr(image_path)
        engine = self._get_engine(language)

        with self._lock:
            try:
                locale.setlocale(locale.LC_NUMERIC, "C")
            except locale.Error:
                pass
            result = engine(image_array)

        txts = getattr(result, "txts", None) or ()
        boxes = getattr(result, "boxes", None)
        scores = getattr(result, "scores", None) or ()

        raw_text = _reconstruct_reading_order(boxes, txts)
        formatted = format_extracted_text(
            raw_text,
            join_lines=join_lines,
            strip_whitespace=strip_whitespace,
        )

        valid_scores = [float(s) for s in scores if s is not None]
        confidence = sum(valid_scores) / len(valid_scores) if valid_scores else 0.0
        duration_ms = int((time.perf_counter() - started) * 1000)
        line_count = len([ln for ln in formatted.splitlines() if ln.strip()])

        return OcrResult(
            raw_text=raw_text,
            formatted_text=formatted,
            confidence=confidence,
            line_count=line_count,
            language=language,
            duration_ms=duration_ms,
            urls=extract_urls(formatted),
            emails=extract_emails(formatted),
        )
