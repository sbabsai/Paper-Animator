import os
import threading
from typing import Callable, List, Optional

import pymupdf
from PIL import Image

from effects_processor import EffectsProcessor


class PDFProcessor:
    """Extracts text match crops from PDFs and renders stylized frames."""

    def __init__(self):
        self._stop_event = threading.Event()
        self.effects = EffectsProcessor()

    def get_frames(
        self,
        pdf_paths: List[str],
        search_text: str,
        settings: dict,
        progress_callback: Optional[Callable[[str], None]] = None,
        cancel_event: Optional[threading.Event] = None,
    ) -> List[Image.Image]:
        """Extract and process frames for every occurrence of search_text across pdf_paths."""
        if not search_text or not search_text.strip():
            return []

        self._stop_event.clear()
        found_frames: List[Image.Image] = []

        def is_cancelled() -> bool:
            return self._stop_event.is_set() or (cancel_event is not None and cancel_event.is_set())

        for pdf_path in pdf_paths:
            if is_cancelled():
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
                        if is_cancelled():
                            break

                        for rect in page.search_for(search_text):
                            if is_cancelled():
                                break

                            frame = self._process_frame(page, rect, settings)
                            found_frames.append(frame)

                            if progress_callback:
                                progress_callback(f"Processed match in {filename} (Page {page_num + 1})")

            except pymupdf.FitzError as e:
                if progress_callback:
                    progress_callback(f"PDF error in {filename}: {e}")
            except Exception as e:
                if progress_callback:
                    progress_callback(f"Unexpected error in {filename}: {e}")

        return found_frames

    def _process_frame(self, page: pymupdf.Page, rect: pymupdf.Rect, settings: dict) -> Image.Image:
        """Render a single matched text rectangle into a centered target-resolution frame."""
        is_preview = settings.get("preview_mode", False)
        orientation = settings.get("orientation", "16:9")

        if orientation == "16:9":
            target_w, target_h = (960, 540) if is_preview else (1920, 1080)
        else:
            target_w, target_h = (540, 960) if is_preview else (1080, 1920)
        aspect_ratio = target_w / target_h

        text_width = max(1.0, rect.x1 - rect.x0)
        text_height = max(1.0, rect.y1 - rect.y0)
        text_center_x = (rect.x0 + rect.x1) / 2.0
        text_center_y = (rect.y0 + rect.y1) / 2.0

        zoom_factor = 4.0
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