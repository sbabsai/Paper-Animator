from dataclasses import asdict, dataclass
import os
import threading
from typing import Callable, List, Optional, Sequence, Tuple

import pymupdf
from PIL import Image

from .effects import EffectsProcessor


@dataclass
class MatchRecord:
    """Metadata for a single searched text occurrence inside a PDF."""

    index: int
    file: str
    page: int
    bbox: List[float]
    context: str

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class FileSearchSummary:
    """Per-file summary produced by PDFProcessor.search_pdfs."""

    path: str
    pages: int
    matches: int
    error: Optional[str] = None

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class SearchResult:
    """Structured search report across one or more PDF files."""

    query: str
    total_matches: int
    files: List[FileSearchSummary]
    matches: List[MatchRecord]
    truncated: bool = False

    def to_dict(self) -> dict:
        return {
            "query": self.query,
            "total_matches": self.total_matches,
            "truncated": self.truncated,
            "files": [f.to_dict() for f in self.files],
            "matches": [m.to_dict() for m in self.matches],
        }


class PDFProcessor:
    """Extracts text match crops from PDFs and renders stylized frames."""

    def __init__(self):
        self._stop_event = threading.Event()
        self.effects = EffectsProcessor()

    @staticmethod
    def resolve_frame_size(settings: dict) -> Tuple[int, int]:
        """Return target (width, height) pixels for given preview/orientation settings."""
        is_preview = settings.get("preview_mode", False)
        orientation = settings.get("orientation", "16:9")
        if orientation == "16:9":
            return (960, 540) if is_preview else (1920, 1080)
        return (540, 960) if is_preview else (1080, 1920)

    @staticmethod
    def _extract_context(
        page: pymupdf.Page,
        rect: pymupdf.Rect,
        search_text: str,
        max_chars: int,
    ) -> str:
        """Extract normalized text centered around a match rectangle."""
        if max_chars <= 0:
            return ""

        pad_y = 1.0 if rect.height > 2.0 else 0.0
        ctx_rect = (
            pymupdf.Rect(rect.x0 - 200, rect.y0 + pad_y, rect.x1 + 200, rect.y1 - pad_y)
            & page.rect
        )
        if ctx_rect.is_empty:
            return ""

        raw = page.get_text("text", clip=ctx_rect)
        normalized = " ".join(raw.split())
        if len(normalized) <= max_chars:
            return normalized

        hit = normalized.lower().find(search_text.strip().lower())
        if hit == -1:
            return normalized[: max(0, max_chars - 3)].rstrip() + "..."

        hit_center = hit + len(search_text.strip()) // 2
        start = max(0, hit_center - max_chars // 2)
        end = start + max_chars
        if end > len(normalized):
            end = len(normalized)
            start = max(0, end - max_chars)

        snippet = normalized[start:end].strip()
        if start > 0:
            snippet = "..." + snippet.lstrip()
        if end < len(normalized):
            snippet = snippet.rstrip() + "..."
        return snippet

    def search_pdfs(
        self,
        pdf_paths: Sequence[str],
        search_text: str,
        max_matches: Optional[int] = None,
        context_chars: int = 120,
    ) -> SearchResult:
        """Search PDFs for occurrences of search_text without rendering frames."""
        if not search_text or not search_text.strip():
            return SearchResult(query=search_text or "", total_matches=0, files=[], matches=[])

        records: List[MatchRecord] = []
        file_summaries: List[FileSearchSummary] = []
        total_matches = 0
        truncated = False

        for pdf_path in pdf_paths:
            filename = os.path.basename(pdf_path)
            if not os.path.exists(pdf_path):
                file_summaries.append(
                    FileSearchSummary(path=pdf_path, pages=0, matches=0, error="File not found")
                )
                continue

            try:
                with pymupdf.open(pdf_path) as doc:
                    if doc.is_encrypted:
                        file_summaries.append(
                            FileSearchSummary(
                                path=pdf_path,
                                pages=len(doc),
                                matches=0,
                                error="Encrypted PDF",
                            )
                        )
                        continue

                    file_matches = 0
                    for page_num, page in enumerate(doc):
                        for rect in page.search_for(search_text):
                            idx = total_matches
                            total_matches += 1
                            file_matches += 1

                            if max_matches is None or len(records) < max_matches:
                                context = self._extract_context(page, rect, search_text, context_chars)
                                records.append(
                                    MatchRecord(
                                        index=idx,
                                        file=filename,
                                        page=page_num + 1,
                                        bbox=[
                                            round(rect.x0, 2),
                                            round(rect.y0, 2),
                                            round(rect.x1, 2),
                                            round(rect.y1, 2),
                                        ],
                                        context=context,
                                    )
                                )
                            else:
                                truncated = True

                    file_summaries.append(
                        FileSearchSummary(path=pdf_path, pages=len(doc), matches=file_matches)
                    )
            except pymupdf.FitzError as e:
                file_summaries.append(
                    FileSearchSummary(path=pdf_path, pages=0, matches=0, error=f"PDF error: {e}")
                )
            except Exception as e:
                file_summaries.append(
                    FileSearchSummary(
                        path=pdf_path, pages=0, matches=0, error=f"Unexpected error: {e}"
                    )
                )

        return SearchResult(
            query=search_text,
            total_matches=total_matches,
            files=file_summaries,
            matches=records,
            truncated=truncated,
        )

    def get_frames(
        self,
        pdf_paths: Sequence[str],
        search_text: str,
        settings: dict,
        progress_callback: Optional[Callable[[str], None]] = None,
        cancel_event: Optional[threading.Event] = None,
        max_frames: Optional[int] = None,
        frame_indices: Optional[Sequence[int]] = None,
    ) -> List[Image.Image]:
        """Extract and process frames for occurrences of search_text across pdf_paths."""
        if not search_text or not search_text.strip():
            return []

        if max_frames is not None and max_frames <= 0:
            return []

        ordered_indices = list(frame_indices) if frame_indices is not None else None
        target_indices = set(ordered_indices) if ordered_indices is not None else None
        if target_indices is not None and not target_indices:
            return []
        max_target_idx = max(target_indices) if target_indices is not None else None

        self._stop_event.clear()
        found_frames: List[Image.Image] = []
        indexed_frames: dict[int, Image.Image] = {}
        match_idx = 0

        def is_cancelled() -> bool:
            return self._stop_event.is_set() or (cancel_event is not None and cancel_event.is_set())

        def reached_limit() -> bool:
            if ordered_indices is None and max_frames is not None and len(found_frames) >= max_frames:
                return True
            if max_target_idx is not None and match_idx > max_target_idx:
                return True
            return False

        for pdf_path in pdf_paths:
            if is_cancelled() or reached_limit():
                break

            filename = os.path.basename(pdf_path)
            if not os.path.exists(pdf_path):
                if progress_callback:
                    progress_callback(f"Skipping missing file: {filename}")
                continue

            try:
                with pymupdf.open(pdf_path) as doc:
                    if doc.is_encrypted:
                        if progress_callback:
                            progress_callback(f"Skipping encrypted file: {filename}")
                        continue

                    for page_num, page in enumerate(doc):
                        if is_cancelled() or reached_limit():
                            break

                        for rect in page.search_for(search_text):
                            if is_cancelled() or reached_limit():
                                break

                            current_idx = match_idx
                            should_render = target_indices is None or current_idx in target_indices
                            match_idx += 1

                            if not should_render:
                                continue

                            frame = self._process_frame(page, rect, settings)
                            if ordered_indices is not None:
                                indexed_frames[current_idx] = frame
                            else:
                                found_frames.append(frame)

                            if progress_callback:
                                progress_callback(f"Processed match in {filename} (Page {page_num + 1})")

            except pymupdf.FitzError as e:
                if progress_callback:
                    progress_callback(f"PDF error in {filename}: {e}")
            except Exception as e:
                if progress_callback:
                    progress_callback(f"Unexpected error in {filename}: {e}")

        if ordered_indices is not None:
            result_frames = [indexed_frames[idx] for idx in ordered_indices if idx in indexed_frames]
            if max_frames is not None:
                return result_frames[:max_frames]
            return result_frames

        return found_frames

    def _process_frame(self, page: pymupdf.Page, rect: pymupdf.Rect, settings: dict) -> Image.Image:
        """Render a single matched text rectangle into a centered target-resolution frame."""
        target_w, target_h = self.resolve_frame_size(settings)
        aspect_ratio = target_w / target_h

        text_width = max(1.0, rect.x1 - rect.x0)
        text_height = max(1.0, rect.y1 - rect.y0)
        text_center_x = (rect.x0 + rect.x1) / 2.0
        text_center_y = (rect.y0 + rect.y1) / 2.0

        zoom_factor = float(settings.get("zoom", 4.0))
        if zoom_factor <= 0:
            raise ValueError(f"zoom must be positive, got {zoom_factor}")
        view_w = text_width * zoom_factor
        view_h = view_w / aspect_ratio

        if view_h < text_height * 1.5:
            view_h = text_height * 2.0
            view_w = view_h * aspect_ratio

        crop_rect = pymupdf.Rect(
            text_center_x - view_w / 2.0,
            text_center_y - view_h / 2.0,
            text_center_x + view_w / 2.0,
            text_center_y + view_h / 2.0,
        )

        dpi_scale = target_w / view_w
        scaled_text_w = text_width * dpi_scale
        scaled_text_h = text_height * dpi_scale

        # Intersect with page bounds and paste onto a fixed-size canvas so text
        # near margins stays properly scaled and centered under the highlight box.
        canvas = Image.new("RGB", (target_w, target_h), (255, 255, 255))
        valid_rect = crop_rect & page.rect

        if not valid_rect.is_empty:
            mat = pymupdf.Matrix(dpi_scale, dpi_scale)
            pix = page.get_pixmap(matrix=mat, clip=valid_rect, alpha=False)
            if pix.width > 0 and pix.height > 0:
                region = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                expected_w = max(1, int(round(valid_rect.width * dpi_scale)))
                expected_h = max(1, int(round(valid_rect.height * dpi_scale)))
                if region.size != (expected_w, expected_h):
                    region = region.resize((expected_w, expected_h), Image.Resampling.LANCZOS)

                paste_x = int(round((valid_rect.x0 - crop_rect.x0) * dpi_scale))
                paste_y = int(round((valid_rect.y0 - crop_rect.y0) * dpi_scale))
                canvas.paste(region, (paste_x, paste_y))

        return self.effects.apply_all_effects(canvas, scaled_text_w, scaled_text_h, settings)

    def stop_processing(self):
        self._stop_event.set()
