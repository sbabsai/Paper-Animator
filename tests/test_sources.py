import io
from pathlib import Path
from unittest.mock import patch

import pytest

from paper_animator.core import (
    download_pdf_url,
    is_remote_pdf_source,
    normalize_pdf_url,
    resolve_pdf_sources,
)


def test_is_remote_pdf_source_and_normalize_arxiv():
    assert is_remote_pdf_source("https://arxiv.org/pdf/1706.03762")
    assert is_remote_pdf_source("https://arxiv.org/abs/1706.03762")
    assert is_remote_pdf_source("arxiv:1706.03762")
    assert is_remote_pdf_source("1706.03762")
    assert is_remote_pdf_source("1706.03762v7")
    assert not is_remote_pdf_source("paper.pdf")
    assert not is_remote_pdf_source("")

    assert normalize_pdf_url("1706.03762") == "https://arxiv.org/pdf/1706.03762.pdf"
    assert normalize_pdf_url("arxiv:1706.03762v7") == "https://arxiv.org/pdf/1706.03762v7.pdf"
    assert normalize_pdf_url("https://arxiv.org/abs/1706.03762") == "https://arxiv.org/pdf/1706.03762.pdf"
    assert normalize_pdf_url("https://arxiv.org/html/1706.03762") == "https://arxiv.org/pdf/1706.03762.pdf"
    assert normalize_pdf_url("https://example.com/my-paper.pdf") == "https://example.com/my-paper.pdf"

    with pytest.raises(ValueError, match="Invalid PDF URL"):
        normalize_pdf_url("not_a_url_or_arxiv_id")


def test_download_pdf_url_caches_and_validates_pdf_header(tmp_path: Path):
    fake_pdf = b"%PDF-1.4\n%fake pdf bytes\n%%EOF"
    call_count = 0

    class FakeResp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *args):
            self.close()

    def fake_urlopen(req, timeout=30.0):
        nonlocal call_count
        call_count += 1
        return FakeResp(fake_pdf)

    with patch("paper_animator.core.sources.urllib.request.urlopen", side_effect=fake_urlopen):
        first = download_pdf_url("1706.03762", cache_dir=tmp_path)
        second = download_pdf_url("https://arxiv.org/abs/1706.03762", cache_dir=tmp_path)

    assert first == second
    assert first.is_file()
    assert first.read_bytes() == fake_pdf
    assert call_count == 1  # second call hits local cache

    # Reject non-PDF responses (e.g. HTML error page)
    with patch(
        "paper_animator.core.sources.urllib.request.urlopen",
        return_value=FakeResp(b"<html><body>Not a PDF</body></html>"),
    ):
        with pytest.raises(ValueError, match="missing %PDF- header"):
            download_pdf_url("https://example.com/bad.pdf", cache_dir=tmp_path)


def test_resolve_pdf_sources_mixes_local_and_remote(tmp_path: Path):
    local_pdf = tmp_path / "local.pdf"
    local_pdf.write_bytes(b"%PDF-1.4\n%%EOF")

    class FakeResp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *args):
            self.close()

    with patch(
        "paper_animator.core.sources.urllib.request.urlopen",
        return_value=FakeResp(b"%PDF-1.4\nremote\n%%EOF"),
    ):
        resolved = resolve_pdf_sources([str(local_pdf), "1706.03762"], cache_dir=tmp_path / "cache")

    assert len(resolved) == 2
    assert resolved[0] == str(local_pdf)
    assert Path(resolved[1]).is_file()
