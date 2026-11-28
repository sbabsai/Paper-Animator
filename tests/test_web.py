from pathlib import Path

import pymupdf
from fastapi.testclient import TestClient

from paper_animator.web import create_app


def _build_pdf_bytes() -> bytes:
    doc = pymupdf.open()
    p1 = doc.new_page(width=595, height=842)
    p1.insert_text((72, 120), "Attention mechanisms power modern transformers.", fontsize=14)
    p1.insert_text((72, 180), "Self-attention connects distant tokens.", fontsize=14)
    data = doc.tobytes()
    doc.close()
    return data


def test_web_app_end_to_end(tmp_path: Path):
    app = create_app(base_temp_dir=tmp_path)
    client = TestClient(app)

    # Index HTML & health & presets
    r_index = client.get("/")
    assert r_index.status_code == 200
    assert "Paper Animator" in r_index.text

    assert client.get("/api/health").json()["ok"] is True
    presets_resp = client.get("/api/presets").json()
    assert "colorblind-safe" in presets_resp["presets"]

    # Upload PDF
    pdf_bytes = _build_pdf_bytes()
    up = client.post(
        "/api/upload",
        files=[("files", ("sample.pdf", pdf_bytes, "application/pdf"))],
    )
    assert up.status_code == 200
    session_id = up.json()["session_id"]
    assert len(up.json()["files"]) == 1

    # Search
    sr = client.post(
        "/api/search",
        json={"session_id": session_id, "text": "attention", "whole_word": True},
    )
    assert sr.status_code == 200
    sr_data = sr.json()
    assert sr_data["total_matches"] == 2

    # Preview
    pv = client.post(
        "/api/preview",
        json={
            "session_id": session_id,
            "text": "attention",
            "style_preset": "paper",
            "show_citation": True,
            "wps": 4.0,
        },
    )
    assert pv.status_code == 200
    pv_data = pv.json()
    assert len(pv_data["frames"]) == 2
    assert pv_data["frames"][0]["data_url"].startswith("data:image/png;base64,")
    assert pv_data["contrast"]["wcag_aaa"] is True
    assert any("photosensitive" in w.lower() for w in pv_data["warnings"])

    # Render GIF + SRT subtitles
    rd = client.post(
        "/api/render",
        json={
            "session_id": session_id,
            "text": "attention",
            "indices": [0, 1],
            "output_format": "gif",
            "transition": "crossfade",
            "subtitles": "srt",
            "wps": 2.0,
            "style_preset": "high-contrast-light",
        },
    )
    assert rd.status_code == 200
    rd_data = rd.json()
    assert rd_data["ok"] is True
    assert rd_data["format"] == "gif"
    assert rd_data["subtitles_url"] is not None

    # Download both artifacts
    dl_gif = client.get(rd_data["download_url"])
    assert dl_gif.status_code == 200
    assert dl_gif.content.startswith(b"GIF8")

    dl_sub = client.get(rd_data["subtitles_url"])
    assert dl_sub.status_code == 200
    assert "00:00:00,000 -->" in dl_sub.text
