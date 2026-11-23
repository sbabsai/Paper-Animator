"""Command-line mode and quick-command preset persistence for Paper Animator."""

import os
from pathlib import Path
from typing import Dict, List, Optional

from pdf_processor import PDFProcessor
from video_renderer import VideoRenderer


class QuickCommandConfig:
    """Reads and writes quickcommand.txt presets."""

    CONFIG_FILE = "quickcommand.txt"

    DEFAULT_CONFIG = {
        "search_text": "",
        "dark_theme": False,
        "highlight": True,
        "chromatic": False,
        "paper": False,
        "orientation": "16:9",
        "blur_type": "None",
        "blur_intensity": "Low",
        "size_multiplier": 1.0,
        "wps": 1.5,
        "audio_path": "",
    }

    @classmethod
    def load(cls, config_file: str = CONFIG_FILE) -> dict:
        config = cls.DEFAULT_CONFIG.copy()
        if not os.path.exists(config_file):
            return config

        try:
            with open(config_file, "r", encoding="utf-8") as f:
                for raw_line in f:
                    line = raw_line.strip()
                    if not line or line.startswith("#") or "=" not in line:
                        continue
                    key, value = line.split("=", 1)
                    key = key.strip()
                    value = value.strip()
                    if key not in config:
                        continue

                    if key in ("dark_theme", "highlight", "chromatic", "paper"):
                        config[key] = value.lower() == "true"
                    elif key in ("size_multiplier", "wps"):
                        try:
                            config[key] = float(value)
                        except ValueError:
                            pass
                    else:
                        config[key] = value
        except OSError as e:
            print(f"Warning: Could not load {config_file}: {e}")

        return config

    @classmethod
    def save(cls, settings: dict, config_file: str = CONFIG_FILE) -> bool:
        try:
            with open(config_file, "w", encoding="utf-8") as f:
                f.write("# Paper Animator Quick Command Settings\n\n")
                for key, value in settings.items():
                    f.write(f"{key}={value}\n")
            return True
        except OSError as e:
            print(f"Error saving {config_file}: {e}")
            return False

    @classmethod
    def save_from_gui(cls, gui_settings: dict, config_file: str = CONFIG_FILE) -> bool:
        config = {
            "search_text": gui_settings.get("last_used_text", ""),
            "dark_theme": gui_settings.get("default_dark_theme", False),
            "highlight": gui_settings.get("default_highlight", True),
            "chromatic": gui_settings.get("default_chromatic", False),
            "paper": gui_settings.get("default_paper", False),
            "orientation": gui_settings.get("default_orientation", "16:9"),
            "blur_type": gui_settings.get("default_blur_type", "None"),
            "blur_intensity": gui_settings.get("default_blur_intensity", "Low"),
            "size_multiplier": gui_settings.get("highlight_size_multiplier", 1.0),
            "wps": gui_settings.get("default_wps", 1.5),
            "audio_path": gui_settings.get("default_audio", ""),
        }
        return cls.save(config, config_file=config_file)


def run_cli_mode(
    pdf_paths: Optional[List[str]] = None,
    search_text: Optional[str] = None,
    output_path: Optional[str] = None,
    overrides: Optional[Dict] = None,
) -> int:
    """Run Paper Animator from the command line. Returns 0 on success, 1 on failure."""
    config = QuickCommandConfig.load()
    if overrides:
        for k, v in overrides.items():
            if v is not None:
                config[k] = v

    interactive = not pdf_paths

    if interactive:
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

    for path in pdf_paths:
        if not os.path.exists(path):
            print(f"Error: File not found: {path}")
            return 1
        if not path.lower().endswith(".pdf"):
            print(f"Error: File must be a PDF: {path}")
            return 1

    if not output_path:
        default_output = str(Path(pdf_paths[0]).with_suffix(".mp4"))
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

    settings = {
        "dark_theme": config["dark_theme"],
        "highlight": config["highlight"],
        "chromatic": config["chromatic"],
        "paper": config["paper"],
        "orientation": config["orientation"],
        "blur_type": config["blur_type"],
        "blur_intensity": config["blur_intensity"],
        "size_multiplier": config["size_multiplier"],
    }

    processor = PDFProcessor()
    frames = processor.get_frames(pdf_paths, search_text, settings, lambda msg: print(f"  {msg}"))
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
