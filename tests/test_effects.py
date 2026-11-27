import pytest
from PIL import Image

from paper_animator.core import (
    EffectsProcessor,
    normalize_blur_intensity,
    normalize_blur_type,
    normalize_orientation,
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
