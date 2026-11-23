import os
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np
import pymupdf
import pytest
from PIL import Image

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from cli_mode import QuickCommandConfig
from config_manager import ConfigManager
from effects_processor import EffectsProcessor
from pdf_processor import PDFProcessor
from video_renderer import VideoRenderer


def _make_sample_pdf(path: Path, words_with_positions):
    doc = pymupdf.open()
    page = doc.new_page(width=400, height=400)
    for text, pos in words_with_positions:
        page.insert_text(pos, text, fontsize=14)
    doc.save(str(path))
    doc.close()


def _make_wav(path: Path, duration_s: float = 0.1, sample_rate: int = 22050):
    n_samples = int(duration_s * sample_rate)
    samples = (np.sin(2 * np.pi * 440 * np.arange(n_samples) / sample_rate) * 16000).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(samples.tobytes())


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


def test_pdf_processor_center_and_edge_matches(tmp_path):
    pdf_path = tmp_path / "sample.pdf"
    _make_sample_pdf(pdf_path, [("Target", (5, 18)), ("Target", (180, 200))])

    processor = PDFProcessor()
    preview_frames = processor.get_frames(
        [str(pdf_path)],
        "Target",
        {"preview_mode": True, "orientation": "16:9", "highlight": True},
    )
    assert len(preview_frames) == 2
    assert all(f.size == (960, 540) for f in preview_frames)

    full_frames = processor.get_frames(
        [str(pdf_path)],
        "Target",
        {"preview_mode": False, "orientation": "9:16", "dark_theme": True},
    )
    assert len(full_frames) == 2
    assert all(f.size == (1080, 1920) for f in full_frames)


def test_video_renderer_with_short_and_long_audio(tmp_path):
    frames = [
        Image.new("RGB", (320, 180), (255, 255, 255)),
        Image.new("RGB", (320, 180), (200, 220, 240)),
    ]
    renderer = VideoRenderer()

    short_wav = tmp_path / "short.wav"
    _make_wav(short_wav, duration_s=0.1)
    out_short = tmp_path / "out_short.mp4"
    assert renderer.save_video(frames, str(out_short), audio_path=str(short_wav), wps=2.0, fps=12)
    assert out_short.exists() and out_short.stat().st_size > 0

    long_wav = tmp_path / "long.wav"
    _make_wav(long_wav, duration_s=1.0)
    out_long = tmp_path / "out_long.mp4"
    assert renderer.save_video(frames, str(out_long), audio_path=str(long_wav), wps=2.0, fps=12)
    assert out_long.exists() and out_long.stat().st_size > 0


def test_config_and_quick_command_roundtrip(tmp_path):
    cfg = ConfigManager(config_dir=tmp_path / "cfg")
    assert cfg.get("last_used_text") == ""
    cfg.add_recent_pdf("/tmp/a.pdf")
    cfg.set_default_audio_path("/tmp/click.wav")
    reloaded = ConfigManager(config_dir=tmp_path / "cfg")
    assert reloaded.get_recent_pdfs() == ["/tmp/a.pdf"]
    assert reloaded.get_default_audio_path() == "/tmp/click.wav"

    qc_file = tmp_path / "quickcommand.txt"
    assert QuickCommandConfig.save_from_gui(
        {"last_used_text": "hello", "default_wps": 2.5, "default_dark_theme": True},
        config_file=str(qc_file),
    )
    loaded_qc = QuickCommandConfig.load(config_file=str(qc_file))
    assert loaded_qc["search_text"] == "hello"
    assert loaded_qc["wps"] == 2.5
    assert loaded_qc["dark_theme"] is True


def test_cli_end_to_end(tmp_path):
    pdf_path = tmp_path / "cli.pdf"
    out_mp4 = tmp_path / "cli_out.mp4"
    _make_sample_pdf(pdf_path, [("Animator", (100, 150))])

    proc = subprocess.run(
        [
            sys.executable,
            str(PROJECT_ROOT / "main.py"),
            "--cli",
            "--pdf",
            str(pdf_path),
            "--text",
            "Animator",
            "-o",
            str(out_mp4),
            "--wps",
            "2.0",
            "--blur",
            "Vertical",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert out_mp4.exists() and out_mp4.stat().st_size > 0
