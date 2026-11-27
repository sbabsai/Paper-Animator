import numpy as np
import pytest
from PIL import Image

from paper_animator.core import (
    EffectsProcessor,
    normalize_blur_intensity,
    normalize_blur_type,
    normalize_orientation,
    parse_color,
)


@pytest.mark.parametrize("blur_type", ["None", "Gaussian", "Vertical", "Radial (Center Clear)"])
@pytest.mark.parametrize("blur_intensity", ["Low", "Medium", "High"])
def test_effects_all_blurs_and_toggles(blur_type, blur_intensity):
    img = Image.new("RGB", (160, 90), (255, 255, 255))
    effects = EffectsProcessor(seed=42)
    out = effects.apply_all_effects(
        img,
        text_width=40,
        text_height=14,
        settings={
            "dark_theme": True,
            "highlight": True,
            "chromatic": True,
            "paper": True,
            "blur_type": blur_type,
            "blur_intensity": blur_intensity,
            "size_multiplier": 1.5,
        },
    )
    assert out.size == (160, 90)
    assert out.mode == "RGB"


def test_normalization_helpers():
    assert normalize_blur_type("radial") == "Radial (Center Clear)"
    assert normalize_blur_type("Radial (Center Clear)") == "Radial (Center Clear)"
    assert normalize_blur_type("gaussian") == "Gaussian"
    assert normalize_blur_type("VERTICAL") == "Vertical"
    assert normalize_blur_type("none") == "None"

    assert normalize_blur_intensity("low") == "Low"
    assert normalize_blur_intensity("MEDIUM") == "Medium"
    assert normalize_blur_intensity("High") == "High"

    assert normalize_orientation("16:9") == "16:9"
    assert normalize_orientation("landscape") == "16:9"
    assert normalize_orientation("9:16") == "9:16"
    assert normalize_orientation("portrait") == "9:16"

    with pytest.raises(ValueError):
        normalize_blur_type("unknown")
    with pytest.raises(ValueError):
        normalize_blur_intensity("extreme")
    with pytest.raises(ValueError):
        normalize_orientation("4:3")


def test_parse_color_formats():
    assert parse_color("yellow") == ((255, 255, 0), None)
    assert parse_color("#f5ebd6") == ((245, 235, 214), None)
    assert parse_color("#abc") == ((170, 187, 204), None)
    rgb, alpha = parse_color("#ff660080")
    assert rgb == (255, 102, 0)
    assert alpha is not None and abs(alpha - (128 / 255.0)) < 1e-3
    assert parse_color("10, 20, 30") == ((10, 20, 30), None)

    for bad in ("notacolor", "#12345", "300,0,0"):
        with pytest.raises(ValueError):
            parse_color(bad)


def test_custom_colors_opacity_and_effect_intensities():
    img = Image.new("RGB", (120, 80), (255, 255, 255))
    effects = EffectsProcessor(seed=7)

    opaque_hl = effects.apply_all_effects(
        img.copy(),
        text_width=30,
        text_height=12,
        settings={
            "bg_color": (245, 235, 214),
            "text_color": (20, 20, 30),
            "highlight": True,
            "highlight_color": (255, 0, 0),
            "highlight_opacity": 0.9,
            "highlight_radius": 2,
            "blur_type": "Radial (Center Clear)",
            "blur_radius": 6.0,
            "radial_clear": 0.35,
            "chromatic": True,
            "chromatic_offset": 3,
            "paper": True,
            "paper_intensity": 0.04,
            "size_multiplier": 1.4,
        },
    )
    transparent_hl = effects.apply_all_effects(
        img.copy(),
        text_width=30,
        text_height=12,
        settings={
            "bg_color": (245, 235, 214),
            "text_color": (20, 20, 30),
            "highlight": True,
            "highlight_color": (255, 0, 0),
            "highlight_opacity": 0.0,
            "highlight_radius": 2,
        },
    )
    # Center pixel inside highlight box should be strongly red in opaque_hl vs cream in transparent_hl
    center_opaque = np.asarray(opaque_hl)[40, 60]
    center_clear = np.asarray(transparent_hl)[40, 60]
    assert center_opaque[0] > center_opaque[1] + 100
    assert tuple(center_clear) == (245, 235, 214)

