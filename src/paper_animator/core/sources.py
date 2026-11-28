"""Remote PDF and arXiv URL resolution with local disk caching."""

from __future__ import annotations

import hashlib
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import List, Optional, Sequence

_ARXIV_NEW_ID_RE = re.compile(r"^(?:arxiv:)?(\d{4}\.\d{4,5}(?:v\d+)?)$", re.IGNORECASE)
_ARXIV_OLD_ID_RE = re.compile(
    r"^(?:arxiv:)?([a-z-]+(?:\.[A-Z]{2})?/\d{7}(?:v\d+)?)$", re.IGNORECASE
)
_ARXIV_URL_RE = re.compile(
    r"^https?://(?:www\.)?arxiv\.org/(?:abs|pdf|html|src)/([^?#]+?)(?:\.pdf)?$",
    re.IGNORECASE,
)

DEFAULT_USER_AGENT = "Paper-Animator/2.2 (+https://github.com/sbabsai/Paper-Animator)"
MAX_DOWNLOAD_BYTES = 100 * 1024 * 1024  # 100 MB safety limit


def is_remote_pdf_source(source: str) -> bool:
    """Return True if *source* is an HTTP(S) URL or an arXiv identifier."""
    raw = source.strip()
    if not raw:
        return False
    lower = raw.lower()
    if lower.startswith("http://") or lower.startswith("https://"):
        return True
    if lower.startswith("arxiv:"):
        return True
    # Only treat bare arXiv IDs as remote when no local file exists with that name
    if not os.path.exists(raw) and (
        _ARXIV_NEW_ID_RE.match(raw) or _ARXIV_OLD_ID_RE.match(raw)
    ):
        return True
    return False


def normalize_pdf_url(source: str) -> str:
    """Convert an arXiv ID, arXiv abstract/HTML URL, or PDF URL into a direct PDF URL."""
    raw = source.strip()

    new_match = _ARXIV_NEW_ID_RE.match(raw)
    if new_match:
        return f"https://arxiv.org/pdf/{new_match.group(1)}.pdf"

    old_match = _ARXIV_OLD_ID_RE.match(raw)
    if old_match:
        return f"https://arxiv.org/pdf/{old_match.group(1)}.pdf"

    arxiv_url_match = _ARXIV_URL_RE.match(raw)
    if arxiv_url_match:
        paper_id = arxiv_url_match.group(1).strip("/")
        return f"https://arxiv.org/pdf/{paper_id}.pdf"

    parsed = urllib.parse.urlparse(raw)
    if parsed.scheme in ("http", "https") and parsed.netloc:
        return raw

    raise ValueError(
        f"Invalid PDF URL or arXiv identifier: '{source}'. "
        "Expected an http(s):// URL or arXiv ID (e.g. 1706.03762 or https://arxiv.org/abs/1706.03762)."
    )


def _safe_cache_filename(url: str) -> str:
    parsed = urllib.parse.urlparse(url)
    url_hash = hashlib.sha256(url.encode("utf-8")).hexdigest()[:12]
    stem = Path(parsed.path).name or "document.pdf"
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", stem)
    if not stem.lower().endswith(".pdf"):
        stem = f"{stem}.pdf"
    return f"{url_hash}_{stem}"


def download_pdf_url(
    source: str,
    *,
    cache_dir: Optional[Path] = None,
    timeout: float = 30.0,
    force_refresh: bool = False,
) -> Path:
    """Download a remote PDF or arXiv paper to the local cache and return its Path."""
    url = normalize_pdf_url(source)
    target_dir = Path(cache_dir) if cache_dir is not None else (Path.home() / ".paper_animator" / "cache" / "pdfs")
    target_dir.mkdir(parents=True, exist_ok=True)
    cached_path = target_dir / _safe_cache_filename(url)

    if cached_path.is_file() and cached_path.stat().st_size > 5 and not force_refresh:
        return cached_path

    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": DEFAULT_USER_AGENT,
            "Accept": "application/pdf,application/octet-stream;q=0.9,*/*;q=0.8",
        },
    )

    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            chunks: List[bytes] = []
            total = 0
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_DOWNLOAD_BYTES:
                    raise ValueError(
                        f"Remote PDF exceeds {MAX_DOWNLOAD_BYTES // (1024 * 1024)} MB limit: {url}"
                    )
                chunks.append(chunk)
            data = b"".join(chunks)
    except urllib.error.HTTPError as exc:
        raise ValueError(f"Failed to download PDF from '{url}': HTTP {exc.code} {exc.reason}") from exc
    except urllib.error.URLError as exc:
        raise ValueError(f"Failed to download PDF from '{url}': {exc.reason}") from exc

    if not data.lstrip()[:5].startswith(b"%PDF-"):
        raise ValueError(
            f"URL '{url}' did not return a valid PDF document (missing %PDF- header)."
        )

    tmp_path = cached_path.with_suffix(".tmp")
    tmp_path.write_bytes(data)
    tmp_path.replace(cached_path)
    return cached_path


def resolve_pdf_sources(
    sources: Sequence[str],
    *,
    cache_dir: Optional[Path] = None,
    timeout: float = 30.0,
) -> List[str]:
    """Validate local PDF paths and resolve/download remote URLs or arXiv IDs."""
    if not sources:
        raise ValueError("At least one PDF file, URL, or arXiv ID is required.")

    resolved: List[str] = []
    for raw_source in sources:
        src = str(raw_source).strip()
        if not src:
            continue

        if is_remote_pdf_source(src):
            local_path = download_pdf_url(src, cache_dir=cache_dir, timeout=timeout)
            resolved.append(str(local_path))
            continue

        if not os.path.exists(src):
            raise ValueError(f"PDF file not found: {src}")
        if not os.path.isfile(src):
            raise ValueError(f"PDF path is not a file: {src}")
        if not src.lower().endswith(".pdf"):
            raise ValueError(f"File must be a PDF: {src}")
        resolved.append(src)

    if not resolved:
        raise ValueError("At least one PDF file, URL, or arXiv ID is required.")
    return resolved
