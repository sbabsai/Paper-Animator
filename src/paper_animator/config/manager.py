import json
import logging
from pathlib import Path
from typing import Any, Dict, List

logger = logging.getLogger(__name__)


class ConfigManager:
    """Manages persistent application configuration and recent file lists."""

    DEFAULT_CONFIG: Dict[str, Any] = {
        "audio_default_path": "",
        "last_used_text": "",
        "default_orientation": "16:9",
        "default_wps": 1.5,
        "default_dark_theme": False,
        "default_highlight": True,
        "default_chromatic": False,
        "default_paper": False,
        "default_blur_type": "None",
        "default_blur_intensity": "Low",
        "highlight_size_multiplier": 1.0,
        "default_zoom": 4.0,
        "default_bg_color": "",
        "default_text_color": "",
        "default_highlight_color": "",
        "default_highlight_opacity": 0.45,
        "default_show_citation": False,
        "default_transition": "cut",
        "default_output_format": "mp4",
        "default_subtitles_format": "none",
        "default_hold_first": "",
        "default_hold_last": "",
        "default_whole_word": False,
        "default_case_sensitive": False,
        "default_regex": False,
        "appearance_mode": "System",
        "ui_scale": "100%",
        "recent_pdf_files": [],
        "recent_output_files": [],
        "window_geometry": "",
    }

    def __init__(self, config_dir: str | Path | None = None):
        if config_dir is None:
            config_dir = Path.home() / ".paper_animator"

        self.config_dir = Path(config_dir)
        self.config_dir.mkdir(parents=True, exist_ok=True)
        self.config_file = self.config_dir / "config.json"
        self.config = self.load_config()

    def load_config(self) -> Dict[str, Any]:
        merged = self.DEFAULT_CONFIG.copy()
        if not self.config_file.exists():
            return merged

        try:
            with open(self.config_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                merged.update(data)
        except (json.JSONDecodeError, OSError) as e:
            logger.warning("Error loading config (%s); using defaults.", e)
        return merged

    def save_config(self) -> bool:
        try:
            with open(self.config_file, "w", encoding="utf-8") as f:
                json.dump(self.config, f, indent=2, ensure_ascii=False)
            return True
        except OSError as e:
            logger.warning("Error saving config: %s", e)
            return False

    def get(self, key: str, default: Any = None) -> Any:
        return self.config.get(key, default)

    def set(self, key: str, value: Any) -> None:
        self.config[key] = value
        self.save_config()

    def update_settings(self, settings: Dict[str, Any]) -> None:
        self.config.update(settings)
        self.save_config()

    def add_recent_pdf(self, pdf_path: str) -> None:
        recent: List[str] = list(self.config.get("recent_pdf_files", []))
        if pdf_path in recent:
            recent.remove(pdf_path)
        recent.insert(0, pdf_path)
        self.config["recent_pdf_files"] = recent[:10]
        self.save_config()

    def get_recent_pdfs(self) -> List[str]:
        return list(self.config.get("recent_pdf_files", []))

    def add_recent_output(self, output_path: str) -> None:
        recent: List[str] = list(self.config.get("recent_output_files", []))
        if output_path in recent:
            recent.remove(output_path)
        recent.insert(0, output_path)
        self.config["recent_output_files"] = recent[:5]
        self.save_config()

    def get_default_audio_path(self) -> str:
        return str(self.config.get("audio_default_path", ""))

    def set_default_audio_path(self, path: str) -> None:
        self.config["audio_default_path"] = path
        self.save_config()
