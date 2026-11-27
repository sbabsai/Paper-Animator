import json
import subprocess
import sys
from pathlib import Path

from PIL import Image

from tests.helpers import PROJECT_ROOT, make_multipage_pdf, make_sample_pdf, make_wav


def _run_main(*args: str, stdin_input: str | None = None):
    return subprocess.run(
        [sys.executable, str(PROJECT_ROOT / "main.py"), *args],
        input=stdin_input,
        capture_output=True,
        text=True,
        check=False,
    )


def _run_module(*args: str):
    return subprocess.run(
        [sys.executable, "-m", "paper_animator", *args],
        capture_output=True,
        text=True,
        check=False,
    )


def test_version_and_module_entrypoint():
    proc_main = _run_main("--version")
    assert proc_main.returncode == 0
    assert "paper-animator" in proc_main.stdout

    proc_mod = _run_module("--version")
    assert proc_mod.returncode == 0
    assert proc_mod.stdout.strip() == proc_main.stdout.strip()


def test_search_command_json_and_zero_matches(tmp_path):
    pdf_path = make_multipage_pdf(
        tmp_path / "paper.pdf",
        [
            [("Transformer attention mechanism", (30, 100))],
            [("Attention weights in decoder", (30, 140)), ("Another attention head", (30, 200))],
        ],
    )

    proc = _run_main("search", str(pdf_path), "--text", "attention", "--max-matches", "2", "--json")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    payload = json.loads(proc.stdout)
    assert payload["ok"] is True
    assert payload["command"] == "search"
    assert payload["total_matches"] == 3
    assert payload["truncated"] is True
    assert len(payload["matches"]) == 2
    assert payload["matches"][0]["page"] == 1
    assert "attention" in payload["matches"][0]["context"].lower()

    zero_proc = _run_main("search", "--pdf", str(pdf_path), "--text", "nonexistent_term", "--json")
    assert zero_proc.returncode == 0
    zero_payload = json.loads(zero_proc.stdout)
    assert zero_payload["ok"] is True
    assert zero_payload["total_matches"] == 0
    assert zero_payload["matches"] == []


def test_search_command_missing_file_json_error(tmp_path):
    proc = _run_main("search", str(tmp_path / "missing.pdf"), "--text", "test", "--json")
    assert proc.returncode == 1
    payload = json.loads(proc.stdout)
    assert payload["ok"] is False
    assert payload["command"] == "search"
    assert "not found" in payload["error"].lower()


def test_preview_command_single_png_and_directory_indices(tmp_path):
    pdf_path = make_multipage_pdf(
        tmp_path / "preview.pdf",
        [
            [("Alpha token", (40, 100)), ("Alpha second", (40, 160))],
            [("Alpha third", (40, 120))],
        ],
    )

    single_png = tmp_path / "single.png"
    proc_single = _run_main(
        "preview",
        str(pdf_path),
        "--text",
        "Alpha",
        "-o",
        str(single_png),
        "--limit",
        "1",
        "--dark",
        "--blur",
        "radial",
        "--json",
    )
    assert proc_single.returncode == 0, proc_single.stdout + proc_single.stderr
    payload_single = json.loads(proc_single.stdout)
    assert payload_single["ok"] is True
    assert payload_single["total_matches"] == 3
    assert payload_single["rendered_frames"] == 1
    assert payload_single["resolution"] == [960, 540]
    assert payload_single["settings"]["blur_type"] == "Radial (Center Clear)"
    assert payload_single["settings"]["dark_theme"] is True
    assert single_png.is_file()
    with Image.open(single_png) as img:
        assert img.size == (960, 540)

    out_dir = tmp_path / "frames_dir"
    proc_multi = _run_main(
        "preview",
        "--pdf",
        str(pdf_path),
        "--text",
        "Alpha",
        "-o",
        str(out_dir),
        "--indices",
        "0,2",
        "--orientation",
        "9:16",
        "--full-res",
        "--json",
    )
    assert proc_multi.returncode == 0, proc_multi.stdout + proc_multi.stderr
    payload_multi = json.loads(proc_multi.stdout)
    assert payload_multi["ok"] is True
    assert payload_multi["rendered_frames"] == 2
    assert payload_multi["rendered_indices"] == [0, 2]
    assert payload_multi["resolution"] == [1080, 1920]
    assert len(payload_multi["files"]) == 2
    for file_path in payload_multi["files"]:
        assert Path(file_path).is_file()


def test_preview_command_validation_errors(tmp_path):
    pdf_path = make_sample_pdf(tmp_path / "one.pdf", [("Solo", (50, 100)), ("Solo", (50, 150))])

    bad_idx = _run_main(
        "preview",
        str(pdf_path),
        "--text",
        "Solo",
        "--indices",
        "5",
        "--json",
    )
    assert bad_idx.returncode == 1
    assert json.loads(bad_idx.stdout)["ok"] is False

    bad_png_multi = _run_main(
        "preview",
        str(pdf_path),
        "--text",
        "Solo",
        "-o",
        str(tmp_path / "multi.png"),
        "--limit",
        "2",
        "--json",
    )
    assert bad_png_multi.returncode == 1
    assert json.loads(bad_png_multi.stdout)["ok"] is False


def test_render_command_json_max_frames_and_audio(tmp_path):
    pdf_path = make_sample_pdf(
        tmp_path / "render.pdf",
        [("Animator", (80, 120)), ("Animator", (80, 180)), ("Animator", (80, 240))],
    )
    wav_path = make_wav(tmp_path / "click.wav", duration_s=0.1)
    out_mp4 = tmp_path / "rendered.mp4"

    proc = _run_main(
        "render",
        str(pdf_path),
        "--text",
        "Animator",
        "-o",
        str(out_mp4),
        "--wps",
        "2.0",
        "--fps",
        "12",
        "--max-frames",
        "2",
        "--dark",
        "--blur",
        "radial",
        "--blur-intensity",
        "medium",
        "--chromatic",
        "--paper",
        "--audio",
        str(wav_path),
        "--json",
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    payload = json.loads(proc.stdout)
    assert payload["ok"] is True
    assert payload["command"] == "render"
    assert payload["frames"] == 2
    assert payload["total_matches"] == 3
    assert payload["truncated"] is True
    assert payload["duration_seconds"] == 1.0
    assert payload["resolution"] == [1920, 1080]
    assert payload["settings"]["blur_type"] == "Radial (Center Clear)"
    assert payload["settings"]["blur_intensity"] == "Medium"
    assert payload["settings"]["chromatic"] is True
    assert payload["settings"]["paper"] is True
    assert out_mp4.is_file() and out_mp4.stat().st_size > 0


def test_render_command_missing_audio_fails_fast(tmp_path):
    pdf_path = make_sample_pdf(tmp_path / "doc.pdf", [("Word", (80, 120))])
    proc = _run_main(
        "render",
        str(pdf_path),
        "--text",
        "Word",
        "--audio",
        str(tmp_path / "missing.wav"),
        "--json",
    )
    assert proc.returncode == 1
    payload = json.loads(proc.stdout)
    assert payload["ok"] is False
    assert "audio" in payload["error"].lower()


def test_legacy_cli_end_to_end_and_non_tty_guard(tmp_path):
    pdf_path = make_sample_pdf(tmp_path / "cli.pdf", [("Animator", (100, 150))])
    out_mp4 = tmp_path / "cli_out.mp4"

    proc = _run_main(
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
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert out_mp4.exists() and out_mp4.stat().st_size > 0

    # Ensure running `--cli` without `--pdf` under non-TTY stdin fails immediately instead of hanging
    non_tty = _run_main("--cli", stdin_input="")
    assert non_tty.returncode == 1
    assert "non-interactive" in non_tty.stderr.lower()


def test_skill_cli_show_path_and_install(tmp_path):
    path_proc = _run_main("skill", "path", "--json")
    assert path_proc.returncode == 0, path_proc.stdout + path_proc.stderr
    path_data = json.loads(path_proc.stdout)
    assert Path(path_data["skill_file"]).is_file()

    show_proc = _run_main("skill", "show")
    assert show_proc.returncode == 0
    assert "name: paper-animator" in show_proc.stdout

    target_dir = tmp_path / "skills_root"
    install_proc = _run_main("skill", "install", "--target", str(target_dir), "--json")
    assert install_proc.returncode == 0, install_proc.stdout + install_proc.stderr
    installed = target_dir / "paper-animator" / "SKILL.md"
    assert installed.is_file()

    # Overwrite without --force should fail cleanly
    dup_proc = _run_main("skill", "install", "--target", str(target_dir), "--json")
    assert dup_proc.returncode == 1
    assert json.loads(dup_proc.stdout)["ok"] is False

    # With --force succeeds
    force_proc = _run_main("skill", "install", "--target", str(target_dir), "--force", "--json")
    assert force_proc.returncode == 0


def test_single_command_full_control_render_and_timing(tmp_path):
    pdf_path = make_sample_pdf(
        tmp_path / "editorial.pdf",
        [
            ("Focus zero", (60, 80)),
            ("Focus one", (60, 140)),
            ("Focus two", (60, 200)),
            ("Focus three", (60, 260)),
        ],
    )
    wav_path = make_wav(tmp_path / "pop.wav", duration_s=0.15)
    out_mp4 = tmp_path / "editorial.mp4"

    proc = _run_main(
        "render",
        str(pdf_path),
        "--text",
        "Focus",
        "-o",
        str(out_mp4),
        "--indices",
        "0,2-3",
        "--wps",
        "2.0",
        "--hold-first",
        "1.0",
        "--hold-last",
        "0.8",
        "--fps",
        "12",
        "--zoom",
        "3.2",
        "--bg-color",
        "cream",
        "--text-color",
        "#111827",
        "--highlight-color",
        "#ff660080",
        "--highlight-radius",
        "6",
        "--blur",
        "radial",
        "--blur-radius",
        "10",
        "--radial-clear",
        "0.3",
        "--chromatic-offset",
        "3",
        "--paper-intensity",
        "0.08",
        "--audio",
        str(wav_path),
        "--json",
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    payload = json.loads(proc.stdout)
    assert payload["ok"] is True
    assert payload["frames"] == 3
    assert payload["rendered_indices"] == [0, 2, 3]
    assert payload["frame_durations"] == [1.0, 0.5, 0.8]
    assert payload["duration_seconds"] == 2.3
    s = payload["settings"]
    assert s["bg_color"] == "#f5ebd6"
    assert s["text_color"] == "#111827"
    assert s["highlight_color"] == "#ff6600"
    assert abs(s["highlight_opacity"] - (128 / 255.0)) < 1e-3
    assert s["highlight_radius"] == 6
    assert s["zoom"] == 3.2
    assert s["blur_radius"] == 10.0
    assert s["radial_clear"] == 0.3
    assert s["chromatic"] is True and s["chromatic_offset"] == 3
    assert s["paper"] is True and s["paper_intensity"] == 0.08
    assert out_mp4.is_file() and out_mp4.stat().st_size > 0


def test_render_explicit_durations_and_auto_dark_bg(tmp_path):
    pdf_path = make_sample_pdf(
        tmp_path / "slate.pdf",
        [("Signal A", (60, 100)), ("Signal B", (60, 180))],
    )
    preview_png = tmp_path / "slate_preview.png"
    p_proc = _run_main(
        "preview",
        str(pdf_path),
        "--text",
        "Signal",
        "-o",
        str(preview_png),
        "--indices",
        "1",
        "--bg-color",
        "slate",
        "--json",
    )
    assert p_proc.returncode == 0, p_proc.stdout + p_proc.stderr
    p_data = json.loads(p_proc.stdout)
    assert p_data["settings"]["bg_color"] == "#1e293b"
    assert p_data["settings"]["dark_theme"] is True

    out_mp4 = tmp_path / "durations.mp4"
    r_proc = _run_main(
        "render",
        str(pdf_path),
        "--text",
        "Signal",
        "-o",
        str(out_mp4),
        "--durations",
        "0.7,0.3",
        "--fps",
        "12",
        "--json",
    )
    assert r_proc.returncode == 0, r_proc.stdout + r_proc.stderr
    r_data = json.loads(r_proc.stdout)
    assert r_data["frame_durations"] == [0.7, 0.3]
    assert r_data["duration_seconds"] == 1.0

    bad_dur = _run_main(
        "render",
        str(pdf_path),
        "--text",
        "Signal",
        "--durations",
        "0.5,0.5,0.5",
        "--json",
    )
    assert bad_dur.returncode == 1
    assert json.loads(bad_dur.stdout)["ok"] is False

