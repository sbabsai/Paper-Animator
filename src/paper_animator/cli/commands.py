import json
import os
from pathlib import Path
import shutil
import sys
from importlib import resources
from typing import Any, Dict, List, Optional, Sequence, Tuple

from paper_animator.config import QuickCommandConfig
from paper_animator.core import (
    PDFProcessor,
    VideoRenderer,
    check_photosensitive_warning,
    color_luminance,
    evaluate_contrast,
    format_hex_rgb,
    get_preset,
    normalize_blur_intensity,
    normalize_blur_type,
    normalize_orientation,
    normalize_output_format,
    normalize_transition,
    parse_color,
    resolve_pdf_sources,
    write_subtitles,
)


def validate_pdf_paths(pdf_paths: Sequence[str]) -> List[str]:
    """Validate local PDF paths and resolve/download remote PDF URLs or arXiv IDs."""
    return resolve_pdf_sources(pdf_paths)


def resolve_skill_file() -> Path:
    """Locate the canonical SKILL.md from the repo checkout or bundled wheel data."""
    repo_skill = Path(__file__).resolve().parents[3] / "skills" / "paper-animator" / "SKILL.md"
    if repo_skill.is_file():
        return repo_skill

    try:
        bundled = resources.files("paper_animator").joinpath("bundled_skill", "SKILL.md")
        with resources.as_file(bundled) as bundled_path:
            if bundled_path.is_file():
                return Path(bundled_path)
    except Exception:
        pass

    raise FileNotFoundError("Could not locate bundled paper-animator SKILL.md.")


def emit_json(payload: Dict[str, Any]) -> None:
    """Write a deterministic single JSON document to stdout."""
    print(json.dumps(payload, indent=2, ensure_ascii=False))


def emit_error(command: str, message: str, as_json: bool = False) -> int:
    """Emit an error either as JSON on stdout or human text on stderr, returning 1."""
    if as_json:
        emit_json({"ok": False, "command": command, "error": message})
    else:
        print(f"Error: {message}", file=sys.stderr)
    return 1


def serialize_settings(settings: Dict[str, Any]) -> Dict[str, Any]:
    """Return a JSON-friendly representation of render/preview settings."""
    out: Dict[str, Any] = {}
    for key, value in settings.items():
        if key == "preview_mode":
            continue
        if key in ("bg_color", "text_color", "highlight_color") and value is not None:
            out[key] = format_hex_rgb(tuple(value))
        else:
            out[key] = value
    return out


def build_render_settings(
    base_config: Optional[Dict[str, Any]] = None,
    *,
    style_preset: Optional[str] = None,
    dark_theme: Optional[bool] = None,
    bg_color: Optional[str] = None,
    text_color: Optional[str] = None,
    highlight: Optional[bool] = None,
    highlight_color: Optional[str] = None,
    highlight_opacity: Optional[float] = None,
    highlight_radius: Optional[int] = None,
    chromatic: Optional[bool] = None,
    chromatic_offset: Optional[int] = None,
    paper: Optional[bool] = None,
    paper_intensity: Optional[float] = None,
    orientation: Optional[str] = None,
    blur_type: Optional[str] = None,
    blur_intensity: Optional[str] = None,
    blur_radius: Optional[float] = None,
    radial_clear: Optional[float] = None,
    size_multiplier: Optional[float] = None,
    zoom: Optional[float] = None,
    show_citation: Optional[bool] = None,
    preview_mode: bool = False,
) -> Dict[str, Any]:
    """Merge base preset/default settings with explicit CLI overrides."""
    base = QuickCommandConfig.DEFAULT_CONFIG.copy()
    if base_config:
        base.update(base_config)

    if style_preset is not None:
        preset_cfg = get_preset(style_preset)
        base.update(preset_cfg)

    resolved_orientation = normalize_orientation(
        orientation if orientation is not None else str(base["orientation"])
    )
    resolved_blur_type = normalize_blur_type(
        blur_type if blur_type is not None else str(base["blur_type"])
    )
    resolved_blur_intensity = normalize_blur_intensity(
        blur_intensity if blur_intensity is not None else str(base["blur_intensity"])
    )

    resolved_size = float(size_multiplier if size_multiplier is not None else base["size_multiplier"])
    if resolved_size <= 0:
        raise ValueError(f"--highlight-size must be positive, got {resolved_size}")

    resolved_zoom = float(zoom if zoom is not None else base.get("zoom", 4.0))
    if resolved_zoom <= 0:
        raise ValueError(f"--zoom must be positive, got {resolved_zoom}")

    effective_bg_raw = bg_color if bg_color is not None else base.get("bg_color")
    parsed_bg: Optional[Tuple[int, int, int]] = None
    if effective_bg_raw is not None:
        if isinstance(effective_bg_raw, str):
            parsed_bg, _ = parse_color(effective_bg_raw)
        else:
            parsed_bg = tuple(int(c) for c in effective_bg_raw)  # type: ignore[assignment]

    effective_text_raw = text_color if text_color is not None else base.get("text_color")
    parsed_text: Optional[Tuple[int, int, int]] = None
    if effective_text_raw is not None:
        if isinstance(effective_text_raw, str):
            parsed_text, _ = parse_color(effective_text_raw)
        else:
            parsed_text = tuple(int(c) for c in effective_text_raw)  # type: ignore[assignment]

    if dark_theme is not None:
        resolved_dark = bool(dark_theme)
    elif bg_color is not None and text_color is None and style_preset is None:
        resolved_dark = color_luminance(parsed_bg) < 128.0 if parsed_bg is not None else bool(base["dark_theme"])
    else:
        resolved_dark = bool(base["dark_theme"])

    effective_hl_raw = highlight_color if highlight_color is not None else base.get("highlight_color")
    parsed_hl_rgb: Optional[Tuple[int, int, int]] = None
    hl_alpha_from_hex: Optional[float] = None
    if effective_hl_raw is not None:
        if isinstance(effective_hl_raw, str):
            parsed_hl_rgb, hl_alpha_from_hex = parse_color(effective_hl_raw)
        else:
            parsed_hl_rgb = tuple(int(c) for c in effective_hl_raw)  # type: ignore[assignment]

    resolved_hl_opacity: Optional[float] = None
    if highlight_opacity is not None:
        if not (0.0 <= highlight_opacity <= 1.0):
            raise ValueError(f"--highlight-opacity must be between 0.0 and 1.0, got {highlight_opacity}")
        resolved_hl_opacity = float(highlight_opacity)
    elif hl_alpha_from_hex is not None:
        resolved_hl_opacity = hl_alpha_from_hex
    elif base.get("highlight_opacity") is not None:
        resolved_hl_opacity = float(base["highlight_opacity"])

    if highlight_radius is not None and highlight_radius < 0:
        raise ValueError(f"--highlight-radius must be >= 0, got {highlight_radius}")

    if highlight is not None:
        resolved_highlight = bool(highlight)
    elif any(v is not None for v in (highlight_color, highlight_opacity, highlight_radius)):
        resolved_highlight = True
    else:
        resolved_highlight = bool(base["highlight"])

    if blur_radius is not None and blur_radius <= 0:
        raise ValueError(f"--blur-radius must be positive, got {blur_radius}")

    resolved_radial_clear = 0.2 if radial_clear is None else float(radial_clear)
    if not (0.0 <= resolved_radial_clear < 1.0):
        raise ValueError(f"--radial-clear must be in [0.0, 1.0), got {resolved_radial_clear}")

    if chromatic_offset is not None and chromatic_offset < 0:
        raise ValueError(f"--chromatic-offset must be >= 0, got {chromatic_offset}")
    resolved_chromatic = (
        bool(chromatic)
        if chromatic is not None
        else (True if (chromatic_offset is not None and chromatic_offset > 0) else bool(base["chromatic"]))
    )

    if paper_intensity is not None and not (0.0 <= paper_intensity <= 1.0):
        raise ValueError(f"--paper-intensity must be between 0.0 and 1.0, got {paper_intensity}")
    resolved_paper = (
        bool(paper)
        if paper is not None
        else (True if (paper_intensity is not None and paper_intensity > 0) else bool(base["paper"]))
    )

    resolved_citation = (
        bool(show_citation)
        if show_citation is not None
        else bool(base.get("show_citation", False))
    )

    settings: Dict[str, Any] = {
        "dark_theme": resolved_dark,
        "bg_color": parsed_bg,
        "text_color": parsed_text,
        "highlight": resolved_highlight,
        "highlight_color": parsed_hl_rgb,
        "highlight_opacity": resolved_hl_opacity,
        "highlight_radius": highlight_radius,
        "chromatic": resolved_chromatic,
        "chromatic_offset": 6 if chromatic_offset is None else int(chromatic_offset),
        "paper": resolved_paper,
        "paper_intensity": 0.06 if paper_intensity is None else float(paper_intensity),
        "orientation": resolved_orientation,
        "blur_type": resolved_blur_type,
        "blur_intensity": resolved_blur_intensity,
        "blur_radius": float(blur_radius) if blur_radius is not None else None,
        "radial_clear": resolved_radial_clear,
        "size_multiplier": resolved_size,
        "zoom": resolved_zoom,
        "show_citation": resolved_citation,
        "preview_mode": preview_mode,
    }
    return settings


def run_search_command(
    pdf_paths: Sequence[str],
    search_text: Optional[str],
    *,
    max_matches: Optional[int] = None,
    context_chars: int = 120,
    whole_word: bool = False,
    case_sensitive: bool = False,
    regex: bool = False,
    as_json: bool = False,
) -> int:
    """Search PDFs for text matches and return structured locations/context."""
    try:
        validated_pdfs = validate_pdf_paths(pdf_paths)
        if not search_text or not search_text.strip():
            raise ValueError("Search text is required (--text).")
        if max_matches is not None and max_matches < 0:
            raise ValueError("--max-matches must be >= 0.")
        if context_chars < 0:
            raise ValueError("--context-chars must be >= 0.")

        processor = PDFProcessor()
        result = processor.search_pdfs(
            validated_pdfs,
            search_text,
            max_matches=max_matches,
            context_chars=context_chars,
            whole_word=whole_word,
            case_sensitive=case_sensitive,
            regex=regex,
        )
    except ValueError as e:
        return emit_error("search", str(e), as_json=as_json)

    file_errors = [f for f in result.files if f.error]
    if file_errors and len(file_errors) == len(result.files):
        msg = "; ".join(f"{Path(f.path).name}: {f.error}" for f in file_errors)
        return emit_error("search", msg, as_json=as_json)

    if as_json:
        payload = {"ok": True, "command": "search", **result.to_dict()}
        emit_json(payload)
        return 0

    print(f'Query: "{result.query}"')
    print(f"Total matches: {result.total_matches}" + (" (showing truncated list)" if result.truncated else ""))
    for f in result.files:
        suffix = f" [ERROR: {f.error}]" if f.error else ""
        warn = f" [WARNING: {f.warning}]" if f.warning else ""
        print(f"  - {f.path} ({f.pages} page(s), {f.matches} match(es)){suffix}{warn}")

    if result.matches:
        print("\nMatches:")
        for m in result.matches:
            snippet = f' "{m.context}"' if m.context else ""
            print(f"  [{m.index}] {m.file} p.{m.page} bbox={m.bbox}{snippet}")
    return 0


def parse_indices_spec(indices_str: str, total_matches: int) -> List[int]:
    """Parse comma-separated indices and inclusive ranges (e.g. '0,2,4-7')."""
    parsed: List[int] = []
    for raw_token in indices_str.split(","):
        token = raw_token.strip()
        if not token:
            continue
        if "-" in token:
            parts = token.split("-", 1)
            try:
                start = int(parts[0].strip())
                end = int(parts[1].strip())
            except ValueError as exc:
                raise ValueError(
                    f"Invalid index range '{token}'. Expected integers like '0,2,4-7'."
                ) from exc
            if start < 0 or end < start or end >= total_matches:
                raise ValueError(
                    f"Index range '{token}' out of bounds (total matches: {total_matches})."
                )
            for idx in range(start, end + 1):
                if idx not in parsed:
                    parsed.append(idx)
        else:
            try:
                idx = int(token)
            except ValueError as exc:
                raise ValueError(
                    f"Invalid frame index '{token}'. Expected integers or ranges like '0,2,4-7'."
                ) from exc
            if idx < 0 or idx >= total_matches:
                raise ValueError(
                    f"Frame index {idx} out of range (total matches: {total_matches})."
                )
            if idx not in parsed:
                parsed.append(idx)

    if not parsed:
        raise ValueError("No valid indices provided in --indices.")
    return parsed


def _resolve_frame_durations(
    frame_count: int,
    *,
    wps: float,
    durations_str: Optional[str],
    hold_first: Optional[float],
    hold_last: Optional[float],
) -> List[float]:
    if durations_str is not None:
        if hold_first is not None or hold_last is not None:
            raise ValueError("Cannot combine --durations with --hold-first or --hold-last.")
        values: List[float] = []
        for raw_token in durations_str.split(","):
            token = raw_token.strip()
            if not token:
                continue
            try:
                val = float(token)
            except ValueError as exc:
                raise ValueError(f"Invalid duration '{token}' in --durations.") from exc
            if val <= 0:
                raise ValueError(f"All durations must be positive, got {val}.")
            values.append(val)
        if not values:
            raise ValueError("--durations cannot be empty.")
        if len(values) == 1:
            return [values[0]] * frame_count
        if len(values) != frame_count:
            raise ValueError(
                f"--durations count ({len(values)}) must match rendered frame count ({frame_count})."
            )
        return values

    base_duration = 1.0 / wps
    durations = [base_duration] * frame_count
    if hold_first is not None:
        if hold_first <= 0:
            raise ValueError(f"--hold-first must be positive, got {hold_first}")
        durations[0] = float(hold_first)
    if hold_last is not None:
        if hold_last <= 0:
            raise ValueError(f"--hold-last must be positive, got {hold_last}")
        durations[-1] = float(hold_last)
    return durations


def run_preview_command(
    pdf_paths: Sequence[str],
    search_text: Optional[str],
    *,
    output_path: Optional[str] = None,
    indices: Optional[str] = None,
    limit: int = 1,
    full_res: bool = False,
    whole_word: bool = False,
    case_sensitive: bool = False,
    regex: bool = False,
    settings_kwargs: Optional[Dict[str, Any]] = None,
    preset_path: Optional[str] = None,
    as_json: bool = False,
) -> int:
    """Render sample PNG frame(s) for visual inspection without encoding video."""
    try:
        validated_pdfs = validate_pdf_paths(pdf_paths)
        if not search_text or not search_text.strip():
            raise ValueError("Search text is required (--text).")

        base_config = None
        if preset_path:
            if not os.path.exists(preset_path):
                raise ValueError(f"Preset file not found: {preset_path}")
            base_config = QuickCommandConfig.load(preset_path)

        settings = build_render_settings(
            base_config,
            **(settings_kwargs or {}),
            preview_mode=not full_res,
        )

        processor = PDFProcessor()
        search_summary = processor.search_pdfs(
            validated_pdfs,
            search_text,
            max_matches=0,
            context_chars=0,
            whole_word=whole_word,
            case_sensitive=case_sensitive,
            regex=regex,
        )
    except ValueError as e:
        return emit_error("preview", str(e), as_json=as_json)

    if search_summary.total_matches == 0:
        return emit_error("preview", f"No matches found for '{search_text}'.", as_json=as_json)

    try:
        if indices is not None:
            selected_indices = parse_indices_spec(indices, search_summary.total_matches)
        else:
            if limit <= 0:
                raise ValueError(f"--limit must be positive, got {limit}.")
            selected_indices = list(range(min(limit, search_summary.total_matches)))
    except ValueError as e:
        return emit_error("preview", str(e), as_json=as_json)

    frames = processor.get_frames(
        validated_pdfs,
        search_text,
        settings,
        frame_indices=selected_indices,
        whole_word=whole_word,
        case_sensitive=case_sensitive,
        regex=regex,
    )
    if not frames:
        return emit_error("preview", "Failed to render preview frames.", as_json=as_json)

    if output_path is None:
        first_pdf = Path(validated_pdfs[0])
        out_dir = first_pdf.with_name(f"{first_pdf.stem}_preview")
        out_dir.mkdir(parents=True, exist_ok=True)
        written_files = []
        for idx, frame in zip(selected_indices, frames):
            target = out_dir / f"frame_{idx:04d}.png"
            frame.save(target, format="PNG")
            written_files.append(str(target))
    elif output_path.lower().endswith(".png"):
        if len(frames) > 1:
            return emit_error(
                "preview",
                "Output path ending with .png can only be used when rendering 1 frame (use a directory path for multiple frames).",
                as_json=as_json,
            )
        target = Path(output_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        frames[0].save(target, format="PNG")
        written_files = [str(target)]
    else:
        out_dir = Path(output_path)
        out_dir.mkdir(parents=True, exist_ok=True)
        written_files = []
        for idx, frame in zip(selected_indices, frames):
            target = out_dir / f"frame_{idx:04d}.png"
            frame.save(target, format="PNG")
            written_files.append(str(target))

    resolution = list(PDFProcessor.resolve_frame_size(settings))
    public_settings = serialize_settings(settings)
    contrast = evaluate_contrast(settings)

    if as_json:
        emit_json(
            {
                "ok": True,
                "command": "preview",
                "query": search_text,
                "total_matches": search_summary.total_matches,
                "rendered_frames": len(written_files),
                "rendered_indices": selected_indices,
                "resolution": resolution,
                "files": written_files,
                "contrast": contrast,
                "settings": public_settings,
            }
        )
        return 0

    print(
        f"Rendered {len(written_files)} preview frame(s) ({resolution[0]}x{resolution[1]}) "
        f"out of {search_summary.total_matches} match(es):"
    )
    for path in written_files:
        print(f"  - {path}")
    if contrast.get("warning"):
        print(f"Warning: {contrast['warning']}", file=sys.stderr)
    return 0


def run_render_command(
    pdf_paths: Sequence[str],
    search_text: Optional[str],
    *,
    output_path: Optional[str] = None,
    output_format: Optional[str] = None,
    wps: Optional[float] = None,
    fps: int = 24,
    audio_path: Optional[str] = None,
    indices: Optional[str] = None,
    max_frames: Optional[int] = None,
    durations: Optional[str] = None,
    hold_first: Optional[float] = None,
    hold_last: Optional[float] = None,
    transition: str = "cut",
    transition_duration: float = 0.15,
    subtitles: Optional[str] = None,
    whole_word: bool = False,
    case_sensitive: bool = False,
    regex: bool = False,
    settings_kwargs: Optional[Dict[str, Any]] = None,
    preset_path: Optional[str] = None,
    as_json: bool = False,
) -> int:
    """Render matched PDF frames into an MP4, WebM, or GIF animation."""
    try:
        validated_pdfs = validate_pdf_paths(pdf_paths)
        if not search_text or not search_text.strip():
            raise ValueError("Search text is required (--text).")

        base_config = None
        if preset_path:
            if not os.path.exists(preset_path):
                raise ValueError(f"Preset file not found: {preset_path}")
            base_config = QuickCommandConfig.load(preset_path)

        settings = build_render_settings(
            base_config,
            **(settings_kwargs or {}),
            preview_mode=False,
        )

        resolved_wps = float(
            wps
            if wps is not None
            else (base_config["wps"] if base_config else QuickCommandConfig.DEFAULT_CONFIG["wps"])
        )
        if resolved_wps <= 0:
            raise ValueError(f"--wps must be positive, got {resolved_wps}")
        if fps <= 0:
            raise ValueError(f"--fps must be positive, got {fps}")
        if max_frames is not None and max_frames <= 0:
            raise ValueError(f"--max-frames must be positive, got {max_frames}")

        resolved_transition = normalize_transition(transition)
        if transition_duration < 0:
            raise ValueError(f"--transition-duration must be >= 0, got {transition_duration}")

        resolved_audio: Optional[str] = None
        if audio_path is not None:
            if audio_path.strip():
                if not os.path.isfile(audio_path):
                    raise ValueError(f"Audio file not found: {audio_path}")
                resolved_audio = audio_path
        elif base_config and base_config.get("audio_path"):
            candidate = str(base_config["audio_path"])
            if os.path.isfile(candidate):
                resolved_audio = candidate

        default_ext = f".{output_format.strip().lower().lstrip('.')}" if output_format else ".mp4"
        resolved_output = output_path or str(Path(validated_pdfs[0]).with_suffix(default_ext))
        resolved_format = normalize_output_format(output_format, resolved_output)

        processor = PDFProcessor()
        search_summary = processor.search_pdfs(
            validated_pdfs,
            search_text,
            max_matches=0,
            context_chars=0,
            whole_word=whole_word,
            case_sensitive=case_sensitive,
            regex=regex,
        )
    except ValueError as e:
        return emit_error("render", str(e), as_json=as_json)

    if search_summary.total_matches == 0:
        return emit_error("render", f"No matches found for '{search_text}'.", as_json=as_json)

    try:
        selected_indices: Optional[List[int]] = None
        if indices is not None:
            selected_indices = parse_indices_spec(indices, search_summary.total_matches)
            if max_frames is not None:
                selected_indices = selected_indices[:max_frames]
            planned_count = len(selected_indices)
        else:
            planned_count = (
                min(max_frames, search_summary.total_matches)
                if max_frames is not None
                else search_summary.total_matches
            )

        frame_durations = _resolve_frame_durations(
            planned_count,
            wps=resolved_wps,
            durations_str=durations,
            hold_first=hold_first,
            hold_last=hold_last,
        )
    except ValueError as e:
        return emit_error("render", str(e), as_json=as_json)

    progress_cb = None if as_json else (lambda msg: print(f"  {msg}"))
    records = []
    frames = []
    for rec, frame in processor.iter_frames(
        validated_pdfs,
        search_text,
        settings,
        progress_callback=progress_cb,
        max_frames=max_frames,
        frame_indices=selected_indices,
        whole_word=whole_word,
        case_sensitive=case_sensitive,
        regex=regex,
        context_chars=120 if subtitles else 0,
    ):
        records.append(rec)
        frames.append(frame)

    if not frames:
        return emit_error("render", "No frames were generated.", as_json=as_json)

    if len(frame_durations) != len(frames):
        frame_durations = frame_durations[: len(frames)]

    if not as_json:
        print(f"Generated {len(frames)} frames. Rendering {resolved_format.upper()}...")

    renderer = VideoRenderer()
    success = renderer.save_video(
        frames,
        resolved_output,
        audio_path=resolved_audio,
        wps=resolved_wps,
        fps=fps,
        durations=frame_durations,
        output_format=resolved_format,
        transition=resolved_transition,
        transition_duration=transition_duration,
    )
    if not success:
        return emit_error("render", "Video rendering failed.", as_json=as_json)

    written_subtitles: Optional[str] = None
    if subtitles:
        sub_arg = subtitles.strip()
        try:
            if sub_arg.lower() in ("srt", "vtt"):
                sub_path = Path(resolved_output).with_suffix(f".{sub_arg.lower()}")
                written = write_subtitles(sub_path, records, frame_durations, fmt=sub_arg.lower())
            else:
                written = write_subtitles(sub_arg, records, frame_durations)
            written_subtitles = str(written)
        except ValueError as e:
            return emit_error("render", str(e), as_json=as_json)

    duration_seconds = round(sum(frame_durations), 3)
    resolution = list(PDFProcessor.resolve_frame_size(settings))
    public_settings = serialize_settings(settings)
    rendered_indices = selected_indices if selected_indices is not None else list(range(len(frames)))
    truncated = len(frames) < search_summary.total_matches
    contrast = evaluate_contrast(settings)

    warnings: List[str] = []
    photo_warn = check_photosensitive_warning(resolved_wps, frame_durations)
    if photo_warn:
        warnings.append(photo_warn)
    if contrast.get("warning"):
        warnings.append(str(contrast["warning"]))
    for f in search_summary.files:
        if f.warning:
            warnings.append(f"{Path(f.path).name}: {f.warning}")

    if as_json:
        emit_json(
            {
                "ok": True,
                "command": "render",
                "query": search_text,
                "input_pdfs": validated_pdfs,
                "output": resolved_output,
                "format": resolved_format,
                "transition": resolved_transition,
                "subtitles": written_subtitles,
                "frames": len(frames),
                "total_matches": search_summary.total_matches,
                "rendered_indices": rendered_indices,
                "truncated": truncated,
                "wps": resolved_wps,
                "fps": fps,
                "frame_durations": [round(d, 3) for d in frame_durations],
                "duration_seconds": duration_seconds,
                "resolution": resolution,
                "audio_path": resolved_audio,
                "contrast": contrast,
                "warnings": warnings,
                "settings": public_settings,
            }
        )
        return 0

    print(f"Video saved to: {resolved_output} ({len(frames)} frames, {duration_seconds:.2f}s)")
    if written_subtitles:
        print(f"Subtitles saved to: {written_subtitles}")
    for w in warnings:
        print(f"Warning: {w}", file=sys.stderr)
    return 0


def run_skill_command(
    action: str,
    *,
    target: Optional[str] = None,
    agent: str = "agents",
    global_install: bool = False,
    force: bool = False,
    as_json: bool = False,
) -> int:
    """Inspect or install the Paper Animator Agent Skill (SKILL.md)."""
    try:
        skill_file = resolve_skill_file()
    except FileNotFoundError as e:
        return emit_error("skill", str(e), as_json=as_json)

    if action == "path":
        if as_json:
            emit_json({"ok": True, "command": "skill", "action": "path", "path": str(skill_file.parent), "skill_file": str(skill_file)})
        else:
            print(str(skill_file.parent))
        return 0

    if action == "show":
        content = skill_file.read_text(encoding="utf-8")
        if as_json:
            emit_json({"ok": True, "command": "skill", "action": "show", "skill_file": str(skill_file), "content": content})
        else:
            print(content, end="")
        return 0

    if action == "install":
        if target:
            base_dir = Path(target).expanduser()
        else:
            agent_dirs = {
                "agents": ".agents/skills",
                "codex": ".agents/skills",
                "claude": ".claude/skills",
                "cursor": ".cursor/skills",
            }
            rel_dir = agent_dirs.get(agent)
            if rel_dir is None:
                return emit_error("skill", f"Unknown agent target '{agent}'.", as_json=as_json)
            root_dir = Path.home() if global_install else Path.cwd()
            base_dir = root_dir / rel_dir

        dest_dir = base_dir / "paper-animator"
        dest_file = dest_dir / "SKILL.md"

        if dest_file.exists() and not force:
            return emit_error(
                "skill",
                f"Skill already exists at {dest_file}. Re-run with --force to overwrite.",
                as_json=as_json,
            )

        dest_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(skill_file, dest_file)

        if as_json:
            emit_json(
                {
                    "ok": True,
                    "command": "skill",
                    "action": "install",
                    "installed_to": str(dest_file),
                    "agent": agent,
                    "global": global_install,
                }
            )
        else:
            print(f"Installed paper-animator skill to: {dest_file}")
        return 0

    return emit_error("skill", f"Unsupported skill action: {action}", as_json=as_json)


def run_cli_mode(
    pdf_paths: Optional[List[str]] = None,
    search_text: Optional[str] = None,
    output_path: Optional[str] = None,
    overrides: Optional[Dict[str, Any]] = None,
    *,
    no_interactive: bool = False,
) -> int:
    """Backward-compatible --cli runner with quickcommand.txt support and non-TTY guard."""
    config = QuickCommandConfig.load()
    if overrides:
        for k, v in overrides.items():
            if v is not None:
                config[k] = v

    interactive = not pdf_paths

    if interactive:
        if no_interactive or not sys.stdin.isatty():
            print(
                "Error: Non-interactive stdin detected and no --pdf provided. "
                "Pass --pdf and --text, or use 'paper-animator render --pdf ... --text ...'.",
                file=sys.stderr,
            )
            return 1

        print("Paper Animator - CLI Mode")
        print("-" * 40)
        print(f"  Search Text:    {config['search_text'] or '(not set)'}")
        print(f"  Dark Theme:     {config['dark_theme']}")
        print(f"  Text Highlight: {config['highlight']}")
        print(f"  Chromatic Ab:   {config['chromatic']}")
        print(f"  Paper Texture:  {config['paper']}")
        print(f"  Orientation:    {config['orientation']}")
        print(f"  Blur:           {config['blur_type']} ({config['blur_intensity']})")
        print(f"  Highlight Size: {config['size_multiplier']}x")
        print(f"  Speed (WPS):    {config['wps']}")
        print(f"  Audio File:     {config['audio_path'] or '(none)'}")
        print()

        pdf_input = input("Enter PDF file path or arXiv/URL: ").strip().strip('"')
        if not pdf_input:
            print("Error: No PDF file specified.")
            return 1
        pdf_paths = [pdf_input]

    try:
        validated_pdfs = validate_pdf_paths(pdf_paths)
    except ValueError as e:
        print(f"Error: {e}")
        return 1

    if not output_path:
        default_output = str(Path(validated_pdfs[0]).with_suffix(".mp4"))
        if interactive:
            entered = input(f"Enter output path [{default_output}]: ").strip().strip('"')
            output_path = entered or default_output
        else:
            output_path = default_output

    if not search_text:
        default_text = config["search_text"]
        if interactive:
            prompt = f"Enter text to search [{default_text}]: " if default_text else "Enter text to search: "
            entered = input(prompt).strip()
            search_text = entered or default_text
        else:
            search_text = default_text

    if not search_text:
        print("Error: No search text specified.")
        return 1

    try:
        settings = build_render_settings(
            dark_theme=bool(config["dark_theme"]),
            highlight=bool(config["highlight"]),
            chromatic=bool(config["chromatic"]),
            paper=bool(config["paper"]),
            orientation=str(config["orientation"]),
            blur_type=str(config["blur_type"]),
            blur_intensity=str(config["blur_intensity"]),
            size_multiplier=float(config["size_multiplier"]),
        )
    except ValueError as e:
        print(f"Error: {e}")
        return 1

    processor = PDFProcessor()
    frames = processor.get_frames(validated_pdfs, search_text, settings, lambda msg: print(f"  {msg}"))
    if not frames:
        print("Error: No matches found.")
        return 1

    print(f"Generated {len(frames)} frames. Rendering video...")
    audio_path = config["audio_path"] if config["audio_path"] and os.path.exists(config["audio_path"]) else None

    renderer = VideoRenderer()
    success = renderer.save_video(frames, output_path, audio_path=audio_path, wps=float(config["wps"]))
    if success:
        print(f"Video saved to: {output_path}")
        return 0

    print("Error: Video rendering failed.")
    return 1
