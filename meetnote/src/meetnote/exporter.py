"""Export meeting transcripts and markers to Markdown, TXT, SRT, VTT, and summary prompts."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from meetnote.storage import MeetingRecord, TranscriptSegment


def format_timestamp(seconds: float) -> str:
    """Format seconds as MM:SS or H:MM:SS."""
    total = max(0, int(round(seconds)))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def format_srt_timestamp(seconds: float, *, vtt: bool = False) -> str:
    ms_total = max(0, int(round(seconds * 1000)))
    hours, rem = divmod(ms_total, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1000)
    sep = "." if vtt else ","
    return f"{hours:02d}:{minutes:02d}:{secs:02d}{sep}{ms:03d}"


def segments_to_plain_text(segments: list[TranscriptSegment]) -> str:
    """Build readable plain text with speaker labels and timestamps."""
    lines: list[str] = []
    for seg in segments:
        text = seg.text.strip()
        if not text:
            continue
        ts = format_timestamp(seg.start)
        if seg.speaker:
            lines.append(f"[{ts}] {seg.speaker}: {text}")
        else:
            lines.append(f"[{ts}] {text}")
    return "\n".join(lines)


def _display_date(iso_str: str) -> str:
    try:
        return datetime.fromisoformat(iso_str).astimezone().strftime("%Y-%m-%d %H:%M")
    except Exception:
        return iso_str


def export_markdown(record: MeetingRecord) -> str:
    lines = [
        f"# {record.title}",
        "",
        f"- **Fecha:** {_display_date(record.created_at)}",
        f"- **Duración:** {format_timestamp(record.duration_sec)}",
    ]
    lang = record.detected_language or record.language
    if lang:
        lines.append(f"- **Idioma:** {lang}")
    if record.model:
        lines.append(f"- **Modelo:** Whisper `{record.model}`")
    lines.append("")

    if record.notes.strip():
        lines.extend(["## Notas", "", record.notes.strip(), ""])

    if record.markers:
        lines.extend(["## Marcadores", ""])
        for m in sorted(record.markers, key=lambda x: x.time_sec):
            lines.append(f"- **[{format_timestamp(m.time_sec)}]** {m.text}")
        lines.append("")

    lines.extend(["## Transcripción", ""])
    if record.segments:
        for seg in record.segments:
            text = seg.text.strip()
            if not text:
                continue
            ts = format_timestamp(seg.start)
            if seg.speaker:
                lines.append(f"**[{ts}] {seg.speaker}:** {text}")
            else:
                lines.append(f"**[{ts}]** {text}")
            lines.append("")
    elif record.transcript_text.strip():
        lines.append(record.transcript_text.strip())
        lines.append("")
    else:
        lines.append("_(Sin transcripción todavía)_")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def export_txt(record: MeetingRecord) -> str:
    header = [
        record.title,
        "=" * max(12, len(record.title)),
        f"Fecha: {_display_date(record.created_at)}",
        f"Duración: {format_timestamp(record.duration_sec)}",
        "",
    ]
    if record.notes.strip():
        header.extend(["NOTAS:", record.notes.strip(), ""])
    if record.markers:
        header.append("MARCADORES:")
        for m in sorted(record.markers, key=lambda x: x.time_sec):
            header.append(f"- [{format_timestamp(m.time_sec)}] {m.text}")
        header.append("")
    header.append("TRANSCRIPCIÓN:")
    body = record.transcript_text.strip() or segments_to_plain_text(record.segments)
    header.append(body or "(Sin transcripción)")
    return "\n".join(header).rstrip() + "\n"


def export_srt(record: MeetingRecord) -> str:
    blocks: list[str] = []
    for idx, seg in enumerate(record.segments, start=1):
        text = seg.text.strip()
        if not text:
            continue
        if seg.speaker:
            text = f"{seg.speaker}: {text}"
        blocks.append(
            f"{idx}\n"
            f"{format_srt_timestamp(seg.start)} --> {format_srt_timestamp(max(seg.end, seg.start + 0.1))}\n"
            f"{text}"
        )
    return "\n\n".join(blocks) + ("\n" if blocks else "")


def export_vtt(record: MeetingRecord) -> str:
    lines = ["WEBVTT", ""]
    for seg in record.segments:
        text = seg.text.strip()
        if not text:
            continue
        if seg.speaker:
            text = f"<v {seg.speaker}>{text}</v>"
        lines.append(
            f"{format_srt_timestamp(seg.start, vtt=True)} --> "
            f"{format_srt_timestamp(max(seg.end, seg.start + 0.1), vtt=True)}"
        )
        lines.append(text)
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def build_summary_prompt(record: MeetingRecord) -> str:
    """Wrap transcript & notes into a ready-to-paste meeting summary prompt."""
    transcript = record.transcript_text.strip() or segments_to_plain_text(record.segments)
    parts = [
        "Actúa como asistente ejecutivo. Resume esta reunión en español con estructura clara:",
        "1. Resumen ejecutivo (3-5 puntos clave)",
        "2. Decisiones tomadas",
        "3. Tareas y próximos pasos (tabla: Tarea | Responsable | Fecha si se menciona)",
        "4. Dudas o temas pendientes",
        "",
        f"Título: {record.title}",
        f"Duración: {format_timestamp(record.duration_sec)}",
    ]
    if record.notes.strip():
        parts.extend(["", "Notas manuales:", record.notes.strip()])
    if record.markers:
        parts.extend(["", "Marcadores:"])
        for m in sorted(record.markers, key=lambda x: x.time_sec):
            parts.append(f"- [{format_timestamp(m.time_sec)}] {m.text}")
    parts.extend(["", "Transcripción:", transcript])
    return "\n".join(parts)


def write_export(record: MeetingRecord, dest: Path, fmt: str) -> Path:
    fmt = fmt.lower().lstrip(".")
    if fmt == "md":
        content = export_markdown(record)
    elif fmt == "srt":
        content = export_srt(record)
    elif fmt == "vtt":
        content = export_vtt(record)
    else:
        content = export_txt(record)
    dest.write_text(content, encoding="utf-8")
    return dest

