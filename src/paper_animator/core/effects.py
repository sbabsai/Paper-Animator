import re
from typing import Optional, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

GAUSSIAN_RADII = {"Low": 2, "Medium": 5, "High": 10}
RADIAL_RADII = {"Low": 4, "Medium": 8, "High": 15}
VERTICAL_KERNELS = {"Low": 9, "Medium": 25, "High": 45}

VALID_BLUR_TYPES = ("None", "Gaussian", "Vertical", "Radial (Center Clear)")
VALID_BLUR_INTENSITIES = ("Low", "Medium", "High")
VALID_ORIENTATIONS = ("16:9", "9:16")

NAMED_COLORS: dict[str, Tuple[int, int, int]] = {
    "yellow": (255, 255, 0),
    "blue": (59, 130, 246),
    "red": (239, 68, 68),
    "green": (34, 197, 94),
    "pink": (236, 72, 153),
    "orange": (249, 115, 22),
    "purple": (168, 85, 247),
    "cyan": (6, 182, 212),
    "white": (255, 255, 255),
    "black": (0, 0, 0),
    "cream": (245, 235, 214),
    "sepia": (244, 236, 216),
    "slate": (30, 41, 59),
    "navy": (15, 23, 42),
}

_BLUR_TYPE_ALIASES = {
    "none": "None",
    "gaussian": "Gaussian",
    "vertical": "Vertical",
    "radial": "Radial (Center Clear)",
    "radial (center clear)": "Radial (Center Clear)",
    "radial_center_clear": "Radial (Center Clear)",
    "radial-center-clear": "Radial (Center Clear)",
}

_BLUR_INTENSITY_ALIASES = {
    "low": "Low",
    "medium": "Medium",
    "high": "High",
}

_ORIENTATION_ALIASES = {
    "16:9": "16:9",
    "landscape": "16:9",
    "9:16": "9:16",
    "portrait": "9:16",
}


def normalize_blur_type(value: str) -> str:
    """Normalize user or agent blur type input to canonical display name."""
    key = value.strip().lower()
    if key in _BLUR_TYPE_ALIASES:
        return _BLUR_TYPE_ALIASES[key]
    raise ValueError(
        f"Invalid blur type '{value}'. Choose from: none, gaussian, vertical, radial."
    )


def normalize_blur_intensity(value: str) -> str:
    """Normalize user or agent blur intensity input to canonical display name."""
    key = value.strip().lower()
    if key in _BLUR_INTENSITY_ALIASES:
        return _BLUR_INTENSITY_ALIASES[key]
    raise ValueError(
        f"Invalid blur intensity '{value}'. Choose from: low, medium, high."
    )


def normalize_orientation(value: str) -> str:
    """Normalize video orientation string to '16:9' or '9:16'."""
    key = value.strip().lower()
    if key in _ORIENTATION_ALIASES:
        return _ORIENTATION_ALIASES[key]
    raise ValueError(
        f"Invalid orientation '{value}'. Choose from: 16:9, 9:16, landscape, portrait."
    )


def parse_color(value: str) -> Tuple[Tuple[int, int, int], Optional[float]]:
    """Parse a named color, hex (#RGB/#RRGGBB/#RRGGBBAA), or 'R,G,B' string."""
    raw = value.strip().lower()
    if raw in NAMED_COLORS:
        return NAMED_COLORS[raw], None

    hex_match = re.fullmatch(r"#?([0-9a-f]{3}|[0-9a-f]{6}|[0-9a-f]{8})", raw)
    if hex_match:
        h = hex_match.group(1)
        if len(h) == 3:
            r, g, b = (int(ch * 2, 16) for ch in h)
            return (r, g, b), None
        if len(h) == 6:
            return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)), None
        r, g, b, a = (int(h[i : i + 2], 16) for i in (0, 2, 4, 6))
        return (r, g, b), round(a / 255.0, 4)

    rgb_match = re.fullmatch(r"(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})", raw)
    if rgb_match:
        channels = tuple(int(c) for c in rgb_match.groups())
        if all(0 <= c <= 255 for c in channels):
            return channels, None  # type: ignore[return-value]

    raise ValueError(
        f"Invalid color '{value}'. Use a color name (e.g. yellow, cream, slate), hex (#RRGGBB), or R,G,B."
    )


def color_luminance(rgb: Tuple[int, int, int]) -> float:
    """Return perceived sRGB brightness in [0, 255]."""
    return 0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]


def relative_luminance(rgb: Tuple[int, int, int]) -> float:
    """Return WCAG 2.1 linearized relative luminance in [0.0, 1.0]."""
    def _linearize(channel: int) -> float:
        s = max(0.0, min(1.0, channel / 255.0))
        return s / 12.92 if s <= 0.04045 else ((s + 0.055) / 1.055) ** 2.4

    r, g, b = (_linearize(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast_ratio(rgb1: Tuple[int, int, int], rgb2: Tuple[int, int, int]) -> float:
    """Return WCAG 2.1 contrast ratio between two RGB colors in [1.0, 21.0]."""
    l1 = relative_luminance(rgb1)
    l2 = relative_luminance(rgb2)
    lighter, darker = (l1, l2) if l1 >= l2 else (l2, l1)
    return round((lighter + 0.05) / (darker + 0.05), 2)


def evaluate_contrast(settings: dict) -> dict:
    """Evaluate WCAG AA/AAA text-vs-background contrast for a settings dictionary."""
    dark_theme = bool(settings.get("dark_theme"))
    bg = settings.get("bg_color")
    text = settings.get("text_color")

    if bg is None:
        eff_bg: Tuple[int, int, int] = (0, 0, 0) if dark_theme else (255, 255, 255)
    else:
        eff_bg = tuple(int(c) for c in bg)  # type: ignore[assignment]

    if text is None:
        eff_text: Tuple[int, int, int] = (255, 255, 255) if dark_theme else (0, 0, 0)
    else:
        eff_text = tuple(int(c) for c in text)  # type: ignore[assignment]

    ratio = contrast_ratio(eff_text, eff_bg)
    wcag_aa = ratio >= 4.5
    wcag_aaa = ratio >= 7.0
    warning = None
    if not wcag_aa:
        warning = (
            f"Low text/background contrast ratio ({ratio:.2f}:1, below WCAG AA 4.5:1). "
            "Consider choosing a high-contrast preset or adjusting text/background colors."
        )
    return {
        "ratio": ratio,
        "wcag_aa": wcag_aa,
        "wcag_aaa": wcag_aaa,
        "bg_color": format_hex_rgb(eff_bg),
        "text_color": format_hex_rgb(eff_text),
        "warning": warning,
    }


def format_hex_rgb(rgb: Tuple[int, int, int]) -> str:
    """Format an (R, G, B) tuple as '#rrggbb'."""
    return f"#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}"


ACCESSIBLE_PRESETS: dict[str, dict] = {
    "paper": {
        "label": "Warm Paper (Editorial)",
        "description": "Cream paper background with dark slate ink and soft yellow highlight (WCAG AAA)",
        "dark_theme": False,
        "bg_color": "#f5ebd6",
        "text_color": "#1e293b",
        "highlight": True,
        "highlight_color": "#fde047",
        "highlight_opacity": 0.45,
        "blur_type": "Radial (Center Clear)",
        "blur_intensity": "Medium",
        "paper": True,
        "chromatic": False,
    },
    "high-contrast-light": {
        "label": "High Contrast Light (AAA)",
        "description": "Pure black text on white background with vivid yellow highlight (21:1)",
        "dark_theme": False,
        "bg_color": "#ffffff",
        "text_color": "#000000",
        "highlight": True,
        "highlight_color": "#facc15",
        "highlight_opacity": 0.5,
        "blur_type": "None",
        "blur_intensity": "Low",
        "paper": False,
        "chromatic": False,
    },
    "high-contrast-dark": {
        "label": "High Contrast Dark (AAA)",
        "description": "Crisp white text on deep charcoal with bright sky highlight (19:1)",
        "dark_theme": True,
        "bg_color": "#0b0f19",
        "text_color": "#ffffff",
        "highlight": True,
        "highlight_color": "#38bdf8",
        "highlight_opacity": 0.45,
        "blur_type": "None",
        "blur_intensity": "Low",
        "paper": False,
        "chromatic": False,
    },
    "colorblind-safe": {
        "label": "Colorblind-Safe (Okabe-Ito)",
        "description": "High-contrast warm white paper with Okabe-Ito amber highlight",
        "dark_theme": False,
        "bg_color": "#fafaf9",
        "text_color": "#111827",
        "highlight": True,
        "highlight_color": "#e69f00",
        "highlight_opacity": 0.42,
        "blur_type": "Radial (Center Clear)",
        "blur_intensity": "Low",
        "paper": False,
        "chromatic": False,
    },
    "sepia-focus": {
        "label": "Sepia Focus (Low Glare)",
        "description": "Reduced-glare sepia paper with dark espresso text and subtle radial blur",
        "dark_theme": False,
        "bg_color": "#f4ecd8",
        "text_color": "#2c2416",
        "highlight": True,
        "highlight_color": "#f59e0b",
        "highlight_opacity": 0.40,
        "blur_type": "Radial (Center Clear)",
        "blur_intensity": "Medium",
        "paper": True,
        "chromatic": False,
    },
    "midnight": {
        "label": "Midnight Slate",
        "description": "Deep navy background with soft light text and cobalt highlight",
        "dark_theme": True,
        "bg_color": "#0f172a",
        "text_color": "#e2e8f0",
        "highlight": True,
        "highlight_color": "#3b82f6",
        "highlight_opacity": 0.48,
        "blur_type": "Radial (Center Clear)",
        "blur_intensity": "Low",
        "paper": False,
        "chromatic": False,
    },
}


def get_preset(name: str) -> dict:
    """Return a copy of a named accessible/visual preset."""
    key = name.strip().lower().replace("_", "-").replace(" ", "-")
    if key not in ACCESSIBLE_PRESETS:
        valid = ", ".join(sorted(ACCESSIBLE_PRESETS))
        raise ValueError(f"Unknown style preset '{name}'. Choose from: {valid}.")
    return dict(ACCESSIBLE_PRESETS[key])


class EffectsProcessor:
    """Applies visual effects to rendered PDF text frames."""

    MAX_RADIAL_MASK_CACHE = 16

    def __init__(self, seed: int | None = None):
        self._rng = np.random.default_rng(seed)
        self._radial_mask_cache: dict[Tuple[int, int, float], Image.Image] = {}

    def apply_all_effects(
        self,
        img: Image.Image,
        text_width: float,
        text_height: float,
        settings: dict,
        citation_text: Optional[str] = None,
    ) -> Image.Image:
        """Apply configured visual effects to a frame."""
        img = self._apply_color_theme(img, settings)

        if settings.get("highlight"):
            img = self._apply_highlight(img, text_width, text_height, settings)

        blur_type = settings.get("blur_type", "None")
        blur_intensity = settings.get("blur_intensity", "Low")
        blur_radius = settings.get("blur_radius")

        if blur_type == "Gaussian":
            radius = float(blur_radius) if blur_radius is not None else GAUSSIAN_RADII.get(blur_intensity, 5)
            if radius > 0:
                img = img.filter(ImageFilter.GaussianBlur(radius=radius))
        elif blur_type == "Vertical":
            kernel = int(round(float(blur_radius))) if blur_radius is not None else VERTICAL_KERNELS.get(blur_intensity, 15)
            img = self._apply_vertical_blur(img, kernel)
        elif blur_type == "Radial (Center Clear)":
            radius = float(blur_radius) if blur_radius is not None else RADIAL_RADII.get(blur_intensity, 8)
            radial_clear = float(settings.get("radial_clear", 0.2))
            img = self._apply_radial_blur(img, radius, clear_zone=radial_clear)

        if settings.get("chromatic"):
            offset = int(settings.get("chromatic_offset", 6))
            if offset > 0:
                img = self._apply_chromatic_aberration(img, offset=offset)

        if settings.get("paper"):
            paper_intensity = float(settings.get("paper_intensity", 0.06))
            if paper_intensity > 0:
                img = self._apply_paper_texture(img, intensity=paper_intensity)

        if settings.get("show_citation") and citation_text:
            img = self._apply_citation_badge(img, citation_text, settings)

        return img

    @staticmethod
    def _apply_color_theme(img: Image.Image, settings: dict) -> Image.Image:
        dark_theme = bool(settings.get("dark_theme"))
        bg_color = settings.get("bg_color")
        text_color = settings.get("text_color")

        if text_color is not None:
            fg = np.array(text_color, dtype=np.float32)
            default_bg = (13, 13, 15) if dark_theme else (255, 255, 255)
            bg = np.array(bg_color if bg_color is not None else default_bg, dtype=np.float32)
            t = np.asarray(img.convert("L"), dtype=np.float32)[..., None] / 255.0
            out = fg * (1.0 - t) + bg * t
            return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8))

        if bg_color is not None:
            bg = np.array(bg_color, dtype=np.float32)
            if dark_theme:
                inv = 255.0 - np.asarray(img, dtype=np.float32)
                out = bg + (255.0 - bg) * (inv / 255.0)
            else:
                arr = np.asarray(img, dtype=np.float32)
                out = arr * (bg / 255.0)
            return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8))

        if dark_theme:
            return ImageOps.invert(img)
        return img

    def _apply_chromatic_aberration(self, img: Image.Image, offset: int = 6) -> Image.Image:
        r, g, b = img.split()
        r_shifted = np.roll(np.asarray(r), -offset, axis=1)
        b_shifted = np.roll(np.asarray(b), offset, axis=1)
        return Image.merge("RGB", (Image.fromarray(r_shifted), g, Image.fromarray(b_shifted)))

    def _apply_paper_texture(self, img: Image.Image, intensity: float = 0.06) -> Image.Image:
        intensity = max(0.0, min(1.0, intensity))
        w, h = img.size
        grain = self._rng.integers(0, 256, size=(h, w, 1), dtype=np.uint8)
        grain_rgb = np.broadcast_to(grain, (h, w, 3))
        noise_img = Image.fromarray(grain_rgb)
        return Image.blend(img, noise_img, alpha=intensity)

    def _apply_vertical_blur(self, img: Image.Image, kernel_size: int) -> Image.Image:
        if kernel_size < 3:
            return img
        if kernel_size % 2 == 0:
            kernel_size += 1

        half = kernel_size // 2
        arr = np.asarray(img, dtype=np.float32)
        padded = np.pad(arr, ((half, half), (0, 0), (0, 0)), mode="edge")
        zero_row = np.zeros((1, arr.shape[1], arr.shape[2]), dtype=np.float32)
        csum = np.cumsum(np.concatenate([zero_row, padded], axis=0), axis=0)
        blurred = (csum[kernel_size:] - csum[:-kernel_size]) / kernel_size
        return Image.fromarray(np.clip(blurred, 0, 255).astype(np.uint8))

    def _get_radial_mask(self, width: int, height: int, clear_zone: float) -> Image.Image:
        key = (width, height, round(clear_zone, 4))
        cached = self._radial_mask_cache.get(key)
        if cached is not None:
            return cached

        y_grid, x_grid = np.ogrid[:height, :width]
        cx, cy = width / 2.0, height / 2.0
        dist = np.sqrt((x_grid - cx) ** 2 + (y_grid - cy) ** 2)
        max_dist = np.sqrt(cx ** 2 + cy ** 2) or 1.0
        normalized = dist / max_dist
        mask_arr = (np.clip((normalized - clear_zone) * 3.0, 0.0, 1.0) * 255.0).astype(np.uint8)
        mask_img = Image.fromarray(mask_arr)

        if len(self._radial_mask_cache) >= self.MAX_RADIAL_MASK_CACHE:
            oldest_key = next(iter(self._radial_mask_cache))
            del self._radial_mask_cache[oldest_key]
        self._radial_mask_cache[key] = mask_img
        return mask_img

    def _apply_radial_blur(
        self,
        img: Image.Image,
        radius: float,
        clear_zone: float = 0.2,
    ) -> Image.Image:
        if radius <= 0:
            return img
        clear_zone = max(0.0, min(0.95, clear_zone))
        blurred_img = img.filter(ImageFilter.GaussianBlur(radius=radius))

        w, h = img.size
        mask_img = self._get_radial_mask(w, h, clear_zone)
        return Image.composite(blurred_img, img, mask_img)

    @staticmethod
    def _load_badge_font(size: int) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
        for candidate in (
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/System/Library/Fonts/Helvetica.ttc",
            "arial.ttf",
        ):
            try:
                return ImageFont.truetype(candidate, size=size)
            except OSError:
                continue
        try:
            return ImageFont.load_default(size=size)
        except TypeError:
            return ImageFont.load_default()

    def _apply_citation_badge(
        self,
        img: Image.Image,
        citation_text: str,
        settings: dict,
    ) -> Image.Image:
        """Draw a subtle high-contrast citation/page badge in the bottom-right corner."""
        w, h = img.size
        font_size = max(14, int(min(w, h) * 0.026))
        font = self._load_badge_font(font_size)

        draw = ImageDraw.Draw(img, "RGBA")
        bbox = draw.textbbox((0, 0), citation_text, font=font)
        text_w = bbox[2] - bbox[0]
        text_h = bbox[3] - bbox[1]

        pad_x = max(10, int(font_size * 0.65))
        pad_y = max(6, int(font_size * 0.35))
        margin = max(14, int(min(w, h) * 0.025))

        x1 = w - margin
        y1 = h - margin
        x0 = max(margin, x1 - text_w - 2 * pad_x)
        y0 = max(margin, y1 - text_h - 2 * pad_y)

        dark_theme = bool(settings.get("dark_theme"))
        if dark_theme:
            pill_bg = (248, 250, 252, 215)
            pill_fg = (15, 23, 42, 255)
        else:
            pill_bg = (15, 23, 42, 215)
            pill_fg = (248, 250, 252, 255)

        radius = max(6, int(font_size * 0.45))
        draw.rounded_rectangle([x0, y0, x1, y1], radius=radius, fill=pill_bg)
        draw.text((x0 + pad_x - bbox[0], y0 + pad_y - bbox[1]), citation_text, font=font, fill=pill_fg)
        return img

    def _apply_highlight(
        self,
        img: Image.Image,
        text_width: float,
        text_height: float,
        settings: dict,
    ) -> Image.Image:
        """Draw a centered highlighter overlay around the matched text."""
        draw = ImageDraw.Draw(img, "RGBA")
        size_multiplier = max(0.5, float(settings.get("size_multiplier", 1.0)))

        img_w, img_h = img.size
        img_cx, img_cy = img_w / 2.0, img_h / 2.0

        highlight_w = text_width * (size_multiplier + 0.12)
        highlight_h = text_height * (size_multiplier + 0.15)

        x0 = max(0.0, img_cx - highlight_w / 2.0)
        y0 = max(0.0, img_cy - highlight_h / 2.0)
        x1 = min(float(img_w), img_cx + highlight_w / 2.0)
        y1 = min(float(img_h), img_cy + highlight_h / 2.0)

        dark_theme = bool(settings.get("dark_theme"))
        custom_rgb = settings.get("highlight_color")
        if custom_rgb is not None:
            rgb = tuple(int(c) for c in custom_rgb)
        elif dark_theme:
            rgb = (59, 130, 246)
        else:
            rgb = (255, 255, 0)

        custom_opacity = settings.get("highlight_opacity")
        if custom_opacity is not None:
            alpha = int(round(max(0.0, min(1.0, float(custom_opacity))) * 255))
        else:
            alpha = 110 if dark_theme else 100

        highlight_color = (rgb[0], rgb[1], rgb[2], alpha)

        custom_radius = settings.get("highlight_radius")
        if custom_radius is not None:
            corner_radius = max(0, int(custom_radius))
        else:
            corner_radius = max(4, min(12, int(highlight_h * 0.15)))

        draw.rounded_rectangle([x0, y0, x1, y1], radius=corner_radius, fill=highlight_color)
        return img
