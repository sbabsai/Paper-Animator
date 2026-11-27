from paper_animator.config import ConfigManager, QuickCommandConfig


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
