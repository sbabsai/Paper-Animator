"""Subtitle (SRT/VTT) export and photosensitive flash-rate guardrails."""

from __future__ import annotations

from pathlib import Path
from typing import Optional, Sequence

from .pdf_processor import MatchRecord

# WCAG 2.3.1 / Harding threshold: >3 full-frame flashes/cuts per second can trigger discomfort.
PHOTOSENSITIVE_WPS_THRESHOLD = 3.0


def check_photosensitive_warning(
    wps: float,
    durations: Optional[Sequence[float]] = None,
) -> Optional[str]:
    """Return a human-readable warning if cut frequency exceeds 3 cuts/second."""
    peak_hz = float(wps)
    if durations:
        min_dur = min(float(d) for d in durations if float(d) > 0)
        peak_hz = max(peak_hz, 1.0 / min_dur)

    if peak_hz > PHOTOSENSITIVE_WPS_THRESHOLD:
        return (
            f"Rapid cut rate detected ({peak_hz:.1f} cuts/sec exceeds the 3 Hz photosensitive "
            "accessibility guideline). Consider lowering speed (<= 3.0 wps) or enabling "
            "the 'crossfade' transition."
        )
    return None


def format_srt_timestamp(seconds: float) -> str:
    """Format seconds as SRT timestamp 'HH:MM:SS,mmm'."""
    total_ms = max(0, int(round(seconds * 1000)))
    hours, rem = divmod(total_ms, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{ms:03d}"


def format_vtt_timestamp(seconds: float) -> str:
    """Format seconds as WebVTT timestamp 'HH:MM:SS.mmm'."""
    total_ms = max(0, int(round(seconds * 1000)))
    hours, rem = divmod(total_ms, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}.{ms:03d}"


def _cue_text(match: MatchRecord) -> str:
    context = (match.context or "").strip()
    location = f"[{match.file}, p. {match.page}]"
    if context:
        return f"{context}\n{location}"
    return location


def generate_srt(matches: Sequence[MatchRecord], durations: Sequence[float]) -> str:
    """Generate SubRip (.srt) caption text aligned to rendered frame durations."""
    if len(matches) != len(durations):
        raise ValueError(
            f"matches count ({len(matches)}) must match durations count ({len(durations)})"
        )

    blocks = []
    cursor = 0.0
    for idx, (match, dur) in enumerate(zip(matches, durations), start=1):
        start = cursor
        end = cursor + float(dur)
        cursor = end
        blocks.append(
            f"{idx}\n"
            f"{format_srt_timestamp(start)} --> {format_srt_timestamp(end)}\n"
            f"{_cue_text(match)}"
        )
    return "\n\n".join(blocks) + ("\n" if blocks else "")


def generate_vtt(matches: Sequence[MatchRecord], durations: Sequence[float]) -> str:
    """Generate WebVTT (.vtt) caption text aligned to rendered frame durations."""
    if len(matches) != len(durations):
        raise ValueError(
            f"matches count ({len(matches)}) must match durations count ({len(durations)})"
        )

    blocks = ["WEBVTT"]
    cursor = 0.0
    for match, dur in zip(matches, durations):
        start = cursor
        end = cursor + float(dur)
        cursor = end
        blocks.append(
            f"{format_vtt_timestamp(start)} --> {format_vtt_timestamp(end)}\n"
            f"{_cue_text(match)}"
        )
    return "\n\n".join(blocks) + "\n"


def write_subtitles(
    output_path: str | Path,
    matches: Sequence[MatchRecord],
    durations: Sequence[float],
    fmt: Optional[str] = None,
) -> Path:
    """Write SRT or VTT subtitles to *output_path* and return the written Path."""
    target = Path(output_path)
    resolved_fmt = (fmt or target.suffix.lstrip(".") or "srt").strip().lower()
    if resolved_fmt not in ("srt", "vtt"):
        raise ValueError(f"Unsupported subtitle format '{resolved_fmt}'. Choose 'srt' or 'vtt'.")

    if target.suffix.lower() not in (".srt", ".vtt"):
        target = target.with_suffix(f".{resolved_fmt}")

    target.parent.mkdir(parents=True, exist_ok=True)
    content = generate_srt(matches, durations) if resolved_fmt == "srt" else generate_vtt(matches, durations)
    target.write_text(content, encoding="utf-8")
    return target
