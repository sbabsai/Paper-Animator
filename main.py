#!/usr/bin/env python3
"""Paper Animator - Convert PDF text occurrences into animated videos."""

import argparse
import logging
import os
import sys
from typing import List, Optional

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def check_dependencies(require_gui: bool = True) -> List[str]:
    """Return display names of missing required Python packages."""
    required = [
        ("pymupdf", "PyMuPDF"),
        ("numpy", "NumPy"),
        ("PIL", "Pillow"),
        ("moviepy", "MoviePy"),
    ]
    if require_gui:
        required.append(("customtkinter", "CustomTkinter"))

    missing = []
    for module, display_name in required:
        try:
            __import__(module)
        except ImportError:
            missing.append(display_name)
    return missing


def setup_logging(debug: bool = False) -> logging.Logger:
    level = logging.DEBUG if debug else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s - %(levelname)s - %(message)s",
        handlers=[logging.StreamHandler(sys.stdout)],
    )
    return logging.getLogger(__name__)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="paper-animator",
        description="Highlight searched text across PDFs and render an animated MP4 video.",
    )
    parser.add_argument("mode", nargs="?", choices=["cli"], help="Optional 'cli' alias for --cli")
    parser.add_argument("-c", "--cli", action="store_true", help="Run in command-line mode")
    parser.add_argument("--debug", action="store_true", help="Enable verbose debug logging")
    parser.add_argument("--pdf", nargs="+", help="Input PDF file(s) for CLI mode")
    parser.add_argument("--text", help="Text to search and highlight in CLI mode")
    parser.add_argument("-o", "--output", help="Output MP4 path in CLI mode")
    parser.add_argument("--wps", type=float, help="Words/frames per second")
    parser.add_argument("--orientation", choices=["16:9", "9:16"], help="Video aspect ratio")
    parser.add_argument("--dark", action="store_true", default=None, help="Enable dark theme")
    parser.add_argument("--no-highlight", action="store_true", default=False, help="Disable text highlight")
    parser.add_argument("--chromatic", action="store_true", default=None, help="Enable chromatic aberration")
    parser.add_argument("--paper", action="store_true", default=None, help="Enable paper grain texture")
    parser.add_argument(
        "--blur",
        choices=["None", "Gaussian", "Vertical", "Radial (Center Clear)"],
        help="Blur effect type",
    )
    parser.add_argument("--blur-intensity", choices=["Low", "Medium", "High"], help="Blur intensity")
    parser.add_argument("--highlight-size", type=float, help="Highlight size multiplier")
    parser.add_argument("--audio", help="Optional audio file played on each transition")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    logger = setup_logging(debug=args.debug)

    cli_requested = args.cli or args.mode == "cli" or args.pdf is not None
    missing = check_dependencies(require_gui=not cli_requested)
    if missing:
        print("Missing required dependencies:", ", ".join(missing))
        print("Install them with: pip install -r requirements.txt")
        return 1

    if cli_requested:
        from cli_mode import run_cli_mode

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
        )

    import customtkinter as ctk
    from tkinter import messagebox
    from gui_controller import GUIController

    try:
        root = ctk.CTk()
        app = GUIController(root)

        def on_closing():
            app.shutdown()
            root.destroy()

        root.protocol("WM_DELETE_WINDOW", on_closing)
        logger.info("Starting Paper Animator...")
        root.mainloop()
        return 0
    except KeyboardInterrupt:
        logger.info("Application interrupted by user")
        return 0
    except Exception as e:
        error_msg = f"An unexpected error occurred: {e}"
        logger.exception(error_msg)
        try:
            messagebox.showerror("Application Error", error_msg)
        except Exception:
            print(error_msg, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
