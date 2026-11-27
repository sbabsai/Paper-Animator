import json
import os
from pathlib import Path
import shutil
import sys
from importlib import resources
from typing import Any, Dict, List, Optional, Sequence

from paper_animator.config import QuickCommandConfig
from paper_animator.core import (
    PDFProcessor,
    VideoRenderer,
    normalize_blur_intensity,
    normalize_blur_type,
    normalize_orientation,
)


def validate_pdf_paths(pdf_paths: Sequence[str]) -> List[str]:
    """Validate that input PDF paths exist, are files, and end with .pdf."""
    if not pdf_paths:
        raise ValueError("At least one PDF file is required (--pdf or positional path).")

    validated: List[str] = []
    for raw_path in pdf_paths:
        path = str(raw_path)
        if not os.path.exists(path):
            raise ValueError(f"PDF file not found: {path}")
        if not os.path.isfile(path):
            raise ValueError(f"PDF path is not a file: {path}")
        if not path.lower().endswith(".pdf"):
            raise ValueError(f"File must be a PDF: {path}")
        validated.append(path)
    return validated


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


def build_render_settings(
    base_config: Optional[Dict[str, Any]] = None,
    *,
    dark_theme: Optional[bool] = None,
    highlight: Optional[bool] = None,
    chromatic: Optional[bool] = None,
    paper: Optional[bool] = None,
    orientation: Optional[str] = None,
    blur_type: Optional[str] = None,
    blur_intensity: Optional[str] = None,
    size_multiplier: Optional[float] = None,
    preview_mode: bool = False,
) -> Dict[str, Any]:
    """Merge base preset/default settings with explicit CLI overrides."""
    base = QuickCommandConfig.DEFAULT_CONFIG.copy()
    if base_config:
        base.update(base_config)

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

    return {
        "dark_theme": bool(base["dark_theme"] if dark_theme is None else dark_theme),
        "highlight": bool(base["highlight"] if highlight is None else highlight),
        "chromatic": bool(base["chromatic"] if chromatic is None else chromatic),
        "paper": bool(base["paper"] if paper is None else paper),
        "orientation": resolved_orientation,
        "blur_type": resolved_blur_type,
        "blur_intensity": resolved_blur_intensity,
        "size_multiplier": resolved_size,
        "preview_mode": preview_mode,
    }


def run_search_command(
    pdf_paths: Sequence[str],
    search_text: Optional[str],
    *,
    max_matches: Optional[int] = None,
    context_chars: int = 120,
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
    except ValueError as e:
        return emit_error("search", str(e), as_json=as_json)

    processor = PDFProcessor()
    result = processor.search_pdfs(
        validated_pdfs,
        search_text,
        max_matches=max_matches,
        context_chars=context_chars,
    )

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
        print(f"  - {f.path} ({f.pages} page(s), {f.matches} match(es)){suffix}")

    if result.matches:
        print("\nMatches:")
        for m in result.matches:
            snippet = f' "{m.context}"' if m.context else ""
            print(f"  [{m.index}] {m.file} p.{m.page} bbox={m.bbox}{snippet}")
    return 0


def _parse_indices(indices_str: Optional[str], limit: int, total_matches: int) -> List[int]:
    if indices_str is not None:
        parsed: List[int] = []
        for token in indices_str.split(","):
            token = token.strip()
            if not token:
                continue
            try:
                idx = int(token)
            except ValueError as exc:
                raise ValueError(f"Invalid frame index '{token}'. Expected comma-separated integers.") from exc
            if idx < 0 or idx >= total_matches:
                raise ValueError(
                    f"Frame index {idx} out of range (total matches: {total_matches})."
                )
            if idx not in parsed:
                parsed.append(idx)
        if not parsed:
            raise ValueError("No valid indices provided in --indices.")
        return parsed

    if limit <= 0:
        raise ValueError(f"--limit must be positive, got {limit}.")
    return list(range(min(limit, total_matches)))


def run_preview_command(
    pdf_paths: Sequence[str],
    search_text: Optional[str],
    *,
    output_path: Optional[str] = None,
    indices: Optional[str] = None,
    limit: int = 1,
    full_res: bool = False,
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
    except ValueError as e:
        return emit_error("preview", str(e), as_json=as_json)

    processor = PDFProcessor()
    search_summary = processor.search_pdfs(validated_pdfs, search_text, max_matches=0, context_chars=0)
    if search_summary.total_matches == 0:
        return emit_error("preview", f"No matches found for '{search_text}'.", as_json=as_json)

    try:
        selected_indices = _parse_indices(indices, limit, search_summary.total_matches)
    except ValueError as e:
        return emit_error("preview", str(e), as_json=as_json)

    frames = processor.get_frames(
        validated_pdfs,
        search_text,
        settings,
        frame_indices=selected_indices,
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
    public_settings = {k: v for k, v in settings.items() if k != "preview_mode"}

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
    return 0


def run_render_command(
    pdf_paths: Sequence[str],
    search_text: Optional[str],
    *,
    output_path: Optional[str] = None,
    wps: Optional[float] = None,
    fps: int = 24,
    audio_path: Optional[str] = None,
    max_frames: Optional[int] = None,
    settings_kwargs: Optional[Dict[str, Any]] = None,
    preset_path: Optional[str] = None,
    as_json: bool = False,
) -> int:
    """Render matched PDF frames into an H.264 MP4 video."""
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

        resolved_output = output_path or str(Path(validated_pdfs[0]).with_suffix(".mp4"))
    except ValueError as e:
        return emit_error("render", str(e), as_json=as_json)

    processor = PDFProcessor()
    search_summary = processor.search_pdfs(validated_pdfs, search_text, max_matches=0, context_chars=0)
    if search_summary.total_matches == 0:
        return emit_error("render", f"No matches found for '{search_text}'.", as_json=as_json)

    progress_cb = None if as_json else (lambda msg: print(f"  {msg}"))
    frames = processor.get_frames(
        validated_pdfs,
        search_text,
        settings,
        progress_callback=progress_cb,
        max_frames=max_frames,
    )
    if not frames:
        return emit_error("render", "No frames were generated.", as_json=as_json)

    if not as_json:
        print(f"Generated {len(frames)} frames. Rendering video...")

    renderer = VideoRenderer()
    success = renderer.save_video(
        frames,
        resolved_output,
        audio_path=resolved_audio,
        wps=resolved_wps,
        fps=fps,
    )
    if not success:
        return emit_error("render", "Video rendering failed.", as_json=as_json)

    duration_seconds = round(len(frames) / resolved_wps, 3)
    resolution = list(PDFProcessor.resolve_frame_size(settings))
    public_settings = {k: v for k, v in settings.items() if k != "preview_mode"}
    truncated = search_summary.total_matches > len(frames)

    if as_json:
        emit_json(
            {
                "ok": True,
                "command": "render",
                "query": search_text,
                "input_pdfs": validated_pdfs,
                "output": resolved_output,
                "frames": len(frames),
                "total_matches": search_summary.total_matches,
                "truncated": truncated,
                "wps": resolved_wps,
                "fps": fps,
                "duration_seconds": duration_seconds,
                "resolution": resolution,
                "audio_path": resolved_audio,
                "settings": public_settings,
            }
        )
        return 0

    print(f"Video saved to: {resolved_output} ({len(frames)} frames, {duration_seconds:.2f}s)")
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

        pdf_input = input("Enter PDF file path: ").strip().strip('"')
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
        settings = build_render_settings(config)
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
