import json
from pathlib import Path

import numpy as np
import pymupdf
import pytest
from PIL import Image

from paper_animator.cli.app import main
from paper_animator.core import (
    ACCESSIBLE_PRESETS,
    EffectsProcessor,
    MatchRecord,
    PDFProcessor,
    VideoRenderer,
    check_photosensitive_warning,
    contrast_ratio,
    evaluate_contrast,
    generate_srt,
    generate_vtt,
    get_preset,
    write_subtitles,
)


def _make_match_test_pdf(path: Path) -> Path:
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((72, 120), "Education about a cat and CATapults and Cat.", fontsize=14)
    page.insert_text((72, 180), "Version 2.1 and Version 2.2 in the paper.", fontsize=14)
    doc.save(str(path))
    doc.close()
    return path


def _make_blank_scanned_pdf(path: Path) -> Path:
    doc = pymupdf.open()
    doc.new_page(width=595, height=842)  # no text at all
    doc.save(str(path))
    doc.close()
    return path


def test_wcag_contrast_and_accessible_presets():
    assert contrast_ratio((0, 0, 0), (255, 255, 255)) == 21.0
    assert contrast_ratio((255, 255, 255), (255, 255, 255)) == 1.0

    low = evaluate_contrast({"dark_theme": False, "bg_color": (200, 200, 200), "text_color": (180, 180, 180)})
    assert not low["wcag_aa"]
    assert low["warning"] is not None

    # Every built-in accessible preset should pass WCAG AAA (>= 7.0)
    for name in ACCESSIBLE_PRESETS:
        preset = get_preset(name)
        from paper_animator.cli.commands import build_render_settings

        settings = build_render_settings(style_preset=name)
        report = evaluate_contrast(settings)
        assert report["wcag_aaa"], f"Preset '{name}' failed WCAG AAA: {report}"


def test_radial_blur_mask_caching_and_citation_badge():
    effects = EffectsProcessor(seed=42)
    img1 = Image.new("RGB", (320, 180), (255, 255, 255))
    img2 = Image.new("RGB", (320, 180), (255, 255, 255))
    settings = {
        "dark_theme": False,
        "highlight": True,
        "blur_type": "Radial (Center Clear)",
        "blur_intensity": "Medium",
        "radial_clear": 0.2,
        "show_citation": True,
    }

    out1 = effects.apply_all_effects(img1, 40, 20, settings, citation_text="paper.pdf · p. 1")
    assert len(effects._radial_mask_cache) == 1
    cached_mask = next(iter(effects._radial_mask_cache.values()))

    out2 = effects.apply_all_effects(img2, 40, 20, settings, citation_text="paper.pdf · p. 2")
    assert len(effects._radial_mask_cache) == 1
    assert next(iter(effects._radial_mask_cache.values())) is cached_mask

    # Citation badge should darken pixels in the bottom-right corner on light theme
    corner = np.asarray(out1)[-30:, -120:]
    assert corner.min() < 100
    assert out2.size == (320, 180)


def test_smart_text_matching_and_scanned_pdf_warning(tmp_path: Path):
    pdf = _make_match_test_pdf(tmp_path / "match.pdf")
    proc = PDFProcessor()

    # Substring (default): matches Edu[cat]ion, [cat], [CAT]apults, [Cat] -> 4
    sub = proc.search_pdfs([str(pdf)], "cat")
    assert sub.total_matches == 4

    # Whole-word: matches only 'cat' and 'Cat' -> 2
    ww = proc.search_pdfs([str(pdf)], "cat", whole_word=True)
    assert ww.total_matches == 2

    # Whole-word + case-sensitive: matches only 'cat' -> 1
    ww_cs = proc.search_pdfs([str(pdf)], "cat", whole_word=True, case_sensitive=True)
    assert ww_cs.total_matches == 1

    # Regex: matches '2.1' and '2.2' -> 2
    rx = proc.search_pdfs([str(pdf)], r"2\.\d", regex=True)
    assert rx.total_matches == 2

    with pytest.raises(ValueError, match="Invalid regular expression"):
        proc.search_pdfs([str(pdf)], "[unclosed", regex=True)

    # Scanned / empty-text PDF warning
    scanned = _make_blank_scanned_pdf(tmp_path / "scanned.pdf")
    scan_res = proc.search_pdfs([str(scanned)], "anything")
    assert scan_res.total_matches == 0
    assert not scan_res.files[0].has_extractable_text
    assert scan_res.files[0].warning is not None
    assert scan_res.to_dict()["warnings"]


def test_subtitles_and_photosensitive_guardrail(tmp_path: Path):
    matches = [
        MatchRecord(index=0, file="paper.pdf", page=1, bbox=[0, 0, 10, 10], context="First attention hit"),
        MatchRecord(index=1, file="paper.pdf", page=2, bbox=[0, 0, 10, 10], context="Second attention hit"),
    ]
    durations = [1.0, 0.5]

    srt = generate_srt(matches, durations)
    assert "00:00:00,000 --> 00:00:01,000" in srt
    assert "00:00:01,000 --> 00:00:01,500" in srt
    assert "First attention hit" in srt

    vtt = generate_vtt(matches, durations)
    assert vtt.startswith("WEBVTT")
    assert "00:00:00.000 --> 00:00:01.000" in vtt

    out_srt = write_subtitles(tmp_path / "captions.srt", matches, durations)
    assert out_srt.is_file()
    assert "Second attention hit" in out_srt.read_text(encoding="utf-8")

    assert check_photosensitive_warning(2.0) is None
    assert check_photosensitive_warning(4.5) is not None
    assert check_photosensitive_warning(2.0, durations=[1.0, 0.2]) is not None


def test_renderer_gif_webm_and_transitions(tmp_path: Path):
    frames = [
        Image.new("RGB", (160, 90), (240, 230, 210)),
        Image.new("RGB", (160, 90), (30, 41, 59)),
    ]
    renderer = VideoRenderer()

    gif_cut = tmp_path / "cut.gif"
    assert renderer.save_video(frames, str(gif_cut), wps=2.0, output_format="gif", transition="cut")
    assert gif_cut.is_file() and gif_cut.stat().st_size > 100

    gif_fade = tmp_path / "fade.gif"
    assert renderer.save_video(
        frames, str(gif_fade), wps=2.0, fps=10, output_format="gif", transition="crossfade", transition_duration=0.15
    )
    assert gif_fade.is_file() and gif_fade.stat().st_size > 100

    mp4_kb = tmp_path / "kb.mp4"
    assert renderer.save_video(
        frames, str(mp4_kb), wps=2.0, fps=12, output_format="mp4", transition="ken-burns"
    )
    assert mp4_kb.is_file() and mp4_kb.stat().st_size > 500


def test_cli_render_gif_subtitles_preset_and_warnings(tmp_path: Path, capsys):
    pdf = _make_match_test_pdf(tmp_path / "cli_new.pdf")
    out_gif = tmp_path / "out.gif"

    code = main(
        [
            "render",
            str(pdf),
            "--text",
            "cat",
            "--whole-word",
            "-o",
            str(out_gif),
            "--style-preset",
            "colorblind-safe",
            "--citation",
            "--transition",
            "crossfade",
            "--wps",
            "4.0",
            "--subtitles",
            "vtt",
            "--json",
        ]
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True
    assert payload["format"] == "gif"
    assert payload["transition"] == "crossfade"
    assert payload["frames"] == 2
    assert payload["contrast"]["wcag_aaa"] is True
    assert any("photosensitive" in w.lower() for w in payload["warnings"])
    assert out_gif.is_file()
    assert Path(payload["subtitles"]).is_file()
    assert Path(payload["subtitles"]).read_text(encoding="utf-8").startswith("WEBVTT")
