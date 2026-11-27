import os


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
