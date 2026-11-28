import argparse
import logging
import sys
from typing import Dict, List, Optional, Sequence

from paper_animator import __version__

SUBCOMMANDS = {"search", "preview", "render", "gui", "web", "skill"}


def check_dependencies(require_gui: bool = True, require_web: bool = False) -> List[str]:
    """Return display names of missing required Python packages."""
    required = [
        ("pymupdf", "PyMuPDF"),
        ("numpy", "NumPy"),
        ("PIL", "Pillow"),
        ("moviepy", "MoviePy"),
    ]
    if require_gui:
        required.append(("customtkinter", "CustomTkinter"))
    if require_web:
        required.extend([("fastapi", "FastAPI"), ("uvicorn", "Uvicorn")])

    missing = []
    for module, display_name in required:
        try:
            __import__(module)
        except ImportError:
            missing.append(display_name)
    return missing


def setup_logging(debug: bool = False) -> logging.Logger:
    level = logging.DEBUG if debug else logging.WARNING
    logging.basicConfig(
        level=level,
        format="%(asctime)s - %(levelname)s - %(message)s",
        handlers=[logging.StreamHandler(sys.stderr)],
    )
    return logging.getLogger(__name__)


def _add_pdf_and_text_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "pdfs",
        nargs="*",
        help="Input PDF file path(s), HTTP(S) PDF URL(s), or arXiv ID(s) (e.g. 1706.03762)",
    )
    parser.add_argument(
        "--pdf",
        nargs="+",
        dest="pdf_flag",
        help="Input PDF file path(s), HTTP(S) PDF URL(s), or arXiv ID(s)",
    )
    parser.add_argument("-t", "--text", help="Word, phrase, or regex pattern to search and highlight")
    parser.add_argument(
        "--whole-word",
        action="store_true",
        default=False,
        help="Match whole words only (avoids substring hits like 'cat' inside 'education')",
    )
    parser.add_argument(
        "--case-sensitive",
        action="store_true",
        default=False,
        help="Perform case-sensitive text matching",
    )
    parser.add_argument(
        "--regex",
        action="store_true",
        default=False,
        help="Interpret --text as a regular expression",
    )


def _add_visual_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--style-preset",
        help=(
            "Named accessible/visual style preset: paper, high-contrast-light, "
            "high-contrast-dark, colorblind-safe, sepia-focus, midnight"
        ),
    )
    parser.add_argument(
        "--orientation",
        help="Video aspect ratio: 16:9 (landscape) or 9:16 (portrait)",
    )
    parser.add_argument(
        "--zoom",
        type=float,
        help="Camera zoom width multiplier around matched word (default: 4.0; smaller = tighter zoom)",
    )
    parser.add_argument(
        "--dark",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Invert frame colors for dark theme (--no-dark to force light)",
    )
    parser.add_argument(
        "--bg-color",
        help="Background paper color (e.g. cream, sepia, slate, #f5ebd6, or R,G,B)",
    )
    parser.add_argument(
        "--text-color",
        help="Foreground text color (e.g. black, #1e293b, or R,G,B)",
    )
    parser.add_argument(
        "--highlight",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Draw highlight box around matched text (--no-highlight to disable)",
    )
    parser.add_argument(
        "--highlight-size",
        type=float,
        help="Highlight size multiplier (default: 1.0)",
    )
    parser.add_argument(
        "--highlight-color",
        help="Highlight box color (e.g. yellow, blue, pink, #ffeb3b, #3b82f680, or R,G,B)",
    )
    parser.add_argument(
        "--highlight-opacity",
        type=float,
        help="Highlight box opacity from 0.0 (transparent) to 1.0 (solid)",
    )
    parser.add_argument(
        "--highlight-radius",
        type=int,
        help="Highlight box corner radius in pixels (default: auto)",
    )
    parser.add_argument(
        "--blur",
        help="Blur effect: none, gaussian, vertical, radial",
    )
    parser.add_argument(
        "--blur-intensity",
        help="Blur intensity preset: low, medium, high",
    )
    parser.add_argument(
        "--blur-radius",
        type=float,
        help="Exact blur radius (or vertical kernel size) overriding --blur-intensity",
    )
    parser.add_argument(
        "--radial-clear",
        type=float,
        help="Sharp center radius fraction for radial blur in [0.0, 1.0) (default: 0.2)",
    )
    parser.add_argument(
        "--chromatic",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Apply chromatic aberration (--no-chromatic to disable)",
    )
    parser.add_argument(
        "--chromatic-offset",
        type=int,
        help="Pixel channel shift for chromatic aberration (default: 6)",
    )
    parser.add_argument(
        "--paper",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Overlay subtle paper grain texture (--no-paper to disable)",
    )
    parser.add_argument(
        "--paper-intensity",
        type=float,
        help="Paper grain blend opacity in [0.0, 1.0] (default: 0.06)",
    )
    parser.add_argument(
        "--citation",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Overlay a subtle filename & page badge in the corner (--no-citation to disable)",
    )
    parser.add_argument(
        "--preset",
        help="Path to quickcommand.txt preset file used as base settings",
    )


def build_parser() -> argparse.ArgumentParser:
    """Build the primary subcommand-based CLI parser."""
    parser = argparse.ArgumentParser(
        prog="paper-animator",
        description=(
            "Highlight searched text across PDFs or arXiv papers and render animated MP4/GIF/WebM videos.\n"
            "Run with no arguments (or `paper-animator gui`) to launch the desktop GUI,\n"
            "or `paper-animator web` to launch the browser-based web app."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("--debug", action="store_true", help="Enable verbose debug logging on stderr")

    subparsers = parser.add_subparsers(dest="subcommand", title="commands")

    # search
    p_search = subparsers.add_parser(
        "search",
        help="Search PDF(s) or arXiv papers for matching text occurrences without rendering video",
    )
    _add_pdf_and_text_args(p_search)
    p_search.add_argument(
        "--max-matches",
        type=int,
        default=None,
        help="Maximum match records to include in output (total count is still computed)",
    )
    p_search.add_argument(
        "--context-chars",
        type=int,
        default=120,
        help="Maximum characters of surrounding context per match (default: 120)",
    )
    p_search.add_argument("--json", action="store_true", help="Emit machine-readable JSON to stdout")
    p_search.add_argument("--debug", action="store_true", default=argparse.SUPPRESS, help="Enable verbose debug logging on stderr")

    # preview
    p_preview = subparsers.add_parser(
        "preview",
        help="Render sample match frame(s) to PNG for quick visual inspection",
    )
    _add_pdf_and_text_args(p_preview)
    p_preview.add_argument(
        "-o",
        "--output",
        help="Output directory (or .png file path when rendering 1 frame)",
    )
    p_preview.add_argument(
        "--indices",
        help="Comma-separated 0-based match indices/ranges to render (e.g. 0,3,5-7)",
    )
    p_preview.add_argument(
        "--limit",
        type=int,
        default=1,
        help="Number of leading frames to render when --indices is omitted (default: 1)",
    )
    p_preview.add_argument(
        "--full-res",
        action="store_true",
        help="Render full 1080p frames instead of fast 540p preview resolution",
    )
    _add_visual_args(p_preview)
    p_preview.add_argument("--json", action="store_true", help="Emit machine-readable JSON to stdout")
    p_preview.add_argument("--debug", action="store_true", default=argparse.SUPPRESS, help="Enable verbose debug logging on stderr")

    # render
    p_render = subparsers.add_parser(
        "render",
        help="Render matched PDF occurrences into an MP4, GIF, or WebM animation",
    )
    _add_pdf_and_text_args(p_render)
    p_render.add_argument("-o", "--output", help="Output file path (.mp4, .gif, or .webm)")
    p_render.add_argument(
        "--format",
        dest="output_format",
        choices=["mp4", "gif", "webm"],
        default=None,
        help="Explicit output format (auto-detected from -o extension when omitted)",
    )
    p_render.add_argument("--wps", type=float, help="Words/frames per second (default: 1.5)")
    p_render.add_argument("--fps", type=int, default=24, help="Output video frame rate (default: 24)")
    p_render.add_argument(
        "--durations",
        help="Comma-separated per-cut durations in seconds (e.g. 1.2,0.4,0.4,1.5)",
    )
    p_render.add_argument(
        "--hold-first",
        type=float,
        help="Duration in seconds for the opening cut (overrides --wps on frame 0)",
    )
    p_render.add_argument(
        "--hold-last",
        type=float,
        help="Duration in seconds for the final cut (overrides --wps on last frame)",
    )
    p_render.add_argument(
        "--transition",
        default="cut",
        help="Transition between frames: cut, crossfade, or ken-burns (default: cut)",
    )
    p_render.add_argument(
        "--transition-duration",
        type=float,
        default=0.15,
        help="Crossfade duration in seconds (default: 0.15)",
    )
    p_render.add_argument(
        "--subtitles",
        help="Export captions/transcript as 'srt', 'vtt', or an explicit .srt/.vtt file path",
    )
    p_render.add_argument("--audio", help="Optional audio file played on each transition")
    p_render.add_argument(
        "--indices",
        help="Comma-separated 0-based match indices/ranges to include in order (e.g. 0,2,4-8)",
    )
    p_render.add_argument(
        "--max-frames",
        type=int,
        default=None,
        help="Cap rendered frames at N matches",
    )
    _add_visual_args(p_render)
    p_render.add_argument("--json", action="store_true", help="Emit machine-readable JSON to stdout")
    p_render.add_argument("--debug", action="store_true", default=argparse.SUPPRESS, help="Enable verbose debug logging on stderr")

    # gui
    p_gui = subparsers.add_parser("gui", help="Launch the CustomTkinter desktop application")
    p_gui.add_argument("--debug", action="store_true", default=argparse.SUPPRESS, help="Enable verbose debug logging on stderr")

    # web
    p_web = subparsers.add_parser("web", help="Launch the browser-based Paper Animator web app")
    p_web.add_argument("--host", default="127.0.0.1", help="Host interface to bind (default: 127.0.0.1)")
    p_web.add_argument("--port", type=int, default=8000, help="Port to listen on (default: 8000)")
    p_web.add_argument("--no-open", action="store_true", help="Do not automatically open the browser")
    p_web.add_argument("--debug", action="store_true", default=argparse.SUPPRESS, help="Enable verbose debug logging on stderr")

    # skill
    p_skill = subparsers.add_parser(
        "skill",
        help="Show or install the bundled Agent Skill (SKILL.md) for AI coding agents",
    )
    skill_sub = p_skill.add_subparsers(dest="skill_action", required=True)

    p_skill_show = skill_sub.add_parser("show", help="Print the SKILL.md instructions")
    p_skill_show.add_argument("--json", action="store_true", help="Emit JSON to stdout")

    p_skill_path = skill_sub.add_parser("path", help="Print the path to the skill folder")
    p_skill_path.add_argument("--json", action="store_true", help="Emit JSON to stdout")

    p_skill_install = skill_sub.add_parser(
        "install",
        help="Install SKILL.md into an AI agent's skills directory",
    )
    p_skill_install.add_argument(
        "--agent",
        choices=["agents", "codex", "claude", "cursor"],
        default="agents",
        help="Target skill convention directory (default: agents -> .agents/skills)",
    )
    p_skill_install.add_argument(
        "--global",
        dest="global_install",
        action="store_true",
        help="Install into home directory (~/.agents/skills, etc.) instead of current directory",
    )
    p_skill_install.add_argument("--target", help="Explicit base skills directory path")
    p_skill_install.add_argument("--force", action="store_true", help="Overwrite existing SKILL.md")
    p_skill_install.add_argument("--json", action="store_true", help="Emit JSON to stdout")

    return parser


def build_legacy_parser() -> argparse.ArgumentParser:
    """Build backward-compatible parser for `--cli`, `cli`, and `--pdf` invocations."""
    parser = argparse.ArgumentParser(
        prog="paper-animator",
        description="Highlight searched text across PDFs and render an animated MP4 video.",
    )
    parser.add_argument("mode", nargs="?", choices=["cli"], help="Optional 'cli' alias for --cli")
    parser.add_argument("-c", "--cli", action="store_true", help="Run in command-line mode")
    parser.add_argument("--no-interactive", action="store_true", help="Fail instead of prompting when stdin is interactive")
    parser.add_argument("--debug", action="store_true", help="Enable verbose debug logging")
    parser.add_argument("--pdf", nargs="+", help="Input PDF file(s) or arXiv/URL(s) for CLI mode")
    parser.add_argument("--text", help="Text to search and highlight in CLI mode")
    parser.add_argument("-o", "--output", help="Output MP4 path in CLI mode")
    parser.add_argument("--wps", type=float, help="Words/frames per second")
    parser.add_argument("--orientation", help="Video aspect ratio (16:9 or 9:16)")
    parser.add_argument("--dark", action="store_true", default=None, help="Enable dark theme")
    parser.add_argument("--no-highlight", action="store_true", default=False, help="Disable text highlight")
    parser.add_argument("--chromatic", action="store_true", default=None, help="Enable chromatic aberration")
    parser.add_argument("--paper", action="store_true", default=None, help="Enable paper grain texture")
    parser.add_argument("--blur", help="Blur effect type")
    parser.add_argument("--blur-intensity", help="Blur intensity (Low, Medium, High)")
    parser.add_argument("--highlight-size", type=float, help="Highlight size multiplier")
    parser.add_argument("--audio", help="Optional audio file played on each transition")
    return parser


def _should_use_legacy_parser(argv: Sequence[str]) -> bool:
    if not argv:
        return False
    idx = 1 if argv[0] == "--debug" and len(argv) > 1 else 0
    first = argv[idx]
    if first in SUBCOMMANDS or first in ("-h", "--help", "--version"):
        return False
    return first == "cli" or any(
        tok in ("-c", "--cli", "--pdf", "--no-interactive") for tok in argv
    )


def _collect_pdfs(args: argparse.Namespace) -> List[str]:
    return list(args.pdf_flag or []) + list(args.pdfs or [])


def _extract_visual_kwargs(args: argparse.Namespace) -> Dict[str, object]:
    return {
        "style_preset": args.style_preset,
        "dark_theme": args.dark,
        "bg_color": args.bg_color,
        "text_color": args.text_color,
        "highlight": args.highlight,
        "highlight_color": args.highlight_color,
        "highlight_opacity": args.highlight_opacity,
        "highlight_radius": args.highlight_radius,
        "chromatic": args.chromatic,
        "chromatic_offset": args.chromatic_offset,
        "paper": args.paper,
        "paper_intensity": args.paper_intensity,
        "orientation": args.orientation,
        "blur_type": args.blur,
        "blur_intensity": args.blur_intensity,
        "blur_radius": args.blur_radius,
        "radial_clear": args.radial_clear,
        "size_multiplier": args.highlight_size,
        "zoom": args.zoom,
        "show_citation": args.citation,
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    raw_argv = list(sys.argv[1:] if argv is None else argv)

    if _should_use_legacy_parser(raw_argv):
        legacy_parser = build_legacy_parser()
        args = legacy_parser.parse_args(raw_argv)
        setup_logging(debug=args.debug)

        missing = check_dependencies(require_gui=False)
        if missing:
            print("Missing required dependencies:", ", ".join(missing), file=sys.stderr)
            print("Install them with: pip install paper-animator", file=sys.stderr)
            return 1

        from paper_animator.cli.commands import run_cli_mode

        overrides = {
            "wps": args.wps,
            "orientation": args.orientation,
            "dark_theme": args.dark,
            "highlight": False if args.no_highlight else None,
            "chromatic": args.chromatic,
            "paper": args.paper,
            "blur_type": args.blur,
            "blur_intensity": args.blur_intensity,
            "size_multiplier": args.highlight_size,
            "audio_path": args.audio,
        }
        return run_cli_mode(
            pdf_paths=args.pdf,
            search_text=args.text,
            output_path=args.output,
            overrides=overrides,
            no_interactive=args.no_interactive,
        )

    parser = build_parser()
    args = parser.parse_args(raw_argv)
    setup_logging(debug=getattr(args, "debug", False))

    subcommand = args.subcommand or "gui"

    if subcommand == "skill":
        from paper_animator.cli.commands import run_skill_command

        return run_skill_command(
            action=args.skill_action,
            target=getattr(args, "target", None),
            agent=getattr(args, "agent", "agents"),
            global_install=getattr(args, "global_install", False),
            force=getattr(args, "force", False),
            as_json=getattr(args, "json", False),
        )

    require_gui = subcommand == "gui"
    require_web = subcommand == "web"
    missing = check_dependencies(require_gui=require_gui, require_web=require_web)
    if missing:
        print("Missing required dependencies:", ", ".join(missing), file=sys.stderr)
        if require_gui:
            print('Install desktop GUI support with: pip install "paper-animator[gui]"', file=sys.stderr)
        elif require_web:
            print('Install web app support with: pip install "paper-animator[web]"', file=sys.stderr)
        else:
            print("Install them with: pip install -r requirements.txt", file=sys.stderr)
        return 1

    if subcommand == "gui":
        from paper_animator.gui import launch_gui

        return launch_gui()

    if subcommand == "web":
        from paper_animator.web import launch_web

        return launch_web(host=args.host, port=args.port, open_browser=not args.no_open)

    from paper_animator.cli.commands import (
        run_preview_command,
        run_render_command,
        run_search_command,
    )

    if subcommand == "search":
        return run_search_command(
            pdf_paths=_collect_pdfs(args),
            search_text=args.text,
            max_matches=args.max_matches,
            context_chars=args.context_chars,
            whole_word=args.whole_word,
            case_sensitive=args.case_sensitive,
            regex=args.regex,
            as_json=args.json,
        )

    if subcommand == "preview":
        return run_preview_command(
            pdf_paths=_collect_pdfs(args),
            search_text=args.text,
            output_path=args.output,
            indices=args.indices,
            limit=args.limit,
            full_res=args.full_res,
            whole_word=args.whole_word,
            case_sensitive=args.case_sensitive,
            regex=args.regex,
            settings_kwargs=_extract_visual_kwargs(args),
            preset_path=args.preset,
            as_json=args.json,
        )

    if subcommand == "render":
        return run_render_command(
            pdf_paths=_collect_pdfs(args),
            search_text=args.text,
            output_path=args.output,
            output_format=args.output_format,
            wps=args.wps,
            fps=args.fps,
            audio_path=args.audio,
            indices=args.indices,
            max_frames=args.max_frames,
            durations=args.durations,
            hold_first=args.hold_first,
            hold_last=args.hold_last,
            transition=args.transition,
            transition_duration=args.transition_duration,
            subtitles=args.subtitles,
            whole_word=args.whole_word,
            case_sensitive=args.case_sensitive,
            regex=args.regex,
            settings_kwargs=_extract_visual_kwargs(args),
            preset_path=args.preset,
            as_json=args.json,
        )

    return 1
