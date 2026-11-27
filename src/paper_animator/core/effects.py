import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageOps

GAUSSIAN_RADII = {"Low": 2, "Medium": 5, "High": 10}
RADIAL_RADII = {"Low": 4, "Medium": 8, "High": 15}
VERTICAL_KERNELS = {"Low": 9, "Medium": 25, "High": 45}

VALID_BLUR_TYPES = ("None", "Gaussian", "Vertical", "Radial (Center Clear)")
VALID_BLUR_INTENSITIES = ("Low", "Medium", "High")
VALID_ORIENTATIONS = ("16:9", "9:16")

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


class EffectsProcessor:
    """Applies visual effects to rendered PDF text frames."""

    def __init__(self, seed: int | None = None):
        self._rng = np.random.default_rng(seed)

    def apply_all_effects(
        self,
        img: Image.Image,
        text_width: float,
        text_height: float,
        settings: dict,
    ) -> Image.Image:
        """Apply configured visual effects to a frame."""
        if settings.get("dark_theme"):
            img = ImageOps.invert(img)

        if settings.get("highlight"):
            img = self._apply_highlight(img, text_width, text_height, settings)

        blur_type = settings.get("blur_type", "None")
        blur_intensity = settings.get("blur_intensity", "Low")

        if blur_type == "Gaussian":
            radius = GAUSSIAN_RADII.get(blur_intensity, 5)
            img = img.filter(ImageFilter.GaussianBlur(radius=radius))
        elif blur_type == "Vertical":
            img = self._apply_vertical_blur(img, blur_intensity)
        elif blur_type == "Radial (Center Clear)":
            img = self._apply_radial_blur(img, blur_intensity)

        if settings.get("chromatic"):
            img = self._apply_chromatic_aberration(img, offset=6)

        if settings.get("paper"):
            img = self._apply_paper_texture(img, intensity=0.06)

        return img

    def _apply_chromatic_aberration(self, img: Image.Image, offset: int = 6) -> Image.Image:
        r, g, b = img.split()
        r_shifted = np.roll(np.asarray(r), -offset, axis=1)
        b_shifted = np.roll(np.asarray(b), offset, axis=1)
        return Image.merge("RGB", (Image.fromarray(r_shifted), g, Image.fromarray(b_shifted)))

    def _apply_paper_texture(self, img: Image.Image, intensity: float = 0.06) -> Image.Image:
        w, h = img.size
        grain = self._rng.integers(0, 256, size=(h, w, 1), dtype=np.uint8)
        grain_rgb = np.broadcast_to(grain, (h, w, 3))
        noise_img = Image.fromarray(grain_rgb)
        return Image.blend(img, noise_img, alpha=intensity)

    def _apply_vertical_blur(self, img: Image.Image, intensity: str) -> Image.Image:
        kernel_size = VERTICAL_KERNELS.get(intensity, 15)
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

    def _apply_radial_blur(self, img: Image.Image, intensity: str) -> Image.Image:
        radius = RADIAL_RADII.get(intensity, 8)
        blurred_img = img.filter(ImageFilter.GaussianBlur(radius=radius))

        w, h = img.size
        y_grid, x_grid = np.ogrid[:h, :w]
        cx, cy = w / 2.0, h / 2.0
        dist = np.sqrt((x_grid - cx) ** 2 + (y_grid - cy) ** 2)
        max_dist = np.sqrt(cx ** 2 + cy ** 2) or 1.0
        normalized = dist / max_dist
        mask_arr = (np.clip((normalized - 0.2) * 3.0, 0.0, 1.0) * 255.0).astype(np.uint8)
        mask_img = Image.fromarray(mask_arr)
        return Image.composite(blurred_img, img, mask_img)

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

        if settings.get("dark_theme"):
            highlight_color = (59, 130, 246, 110)
        else:
            highlight_color = (255, 255, 0, 100)

        corner_radius = max(4, min(12, int(highlight_h * 0.15)))
        draw.rounded_rectangle([x0, y0, x1, y1], radius=corner_radius, fill=highlight_color)
        return img
