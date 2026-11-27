import pytest
from PIL import Image

from paper_animator.core import VideoRenderer
from tests.helpers import make_wav


def test_video_renderer_with_short_and_long_audio(tmp_path):
    frames = [
        Image.new("RGB", (320, 180), (255, 255, 255)),
        Image.new("RGB", (320, 180), (200, 220, 240)),
    ]
    renderer = VideoRenderer()

    short_wav = make_wav(tmp_path / "short.wav", duration_s=0.1)
    out_short = tmp_path / "out_short.mp4"
    assert renderer.save_video(frames, str(out_short), audio_path=str(short_wav), wps=2.0, fps=12)
    assert out_short.exists() and out_short.stat().st_size > 0

    long_wav = make_wav(tmp_path / "long.wav", duration_s=1.0)
    out_long = tmp_path / "out_long.mp4"
    assert renderer.save_video(frames, str(out_long), audio_path=str(long_wav), wps=2.0, fps=12)
    assert out_long.exists() and out_long.stat().st_size > 0


def test_video_renderer_validates_wps_and_fps(tmp_path):
    frames = [Image.new("RGB", (160, 90), (255, 255, 255))]
    renderer = VideoRenderer()

    with pytest.raises(ValueError):
        renderer.save_video(frames, str(tmp_path / "bad_wps.mp4"), wps=0)
    with pytest.raises(ValueError):
        renderer.save_video(frames, str(tmp_path / "bad_fps.mp4"), wps=1.0, fps=0)
