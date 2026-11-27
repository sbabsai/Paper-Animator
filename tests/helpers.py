import wave
from pathlib import Path
from typing import Iterable, Tuple

import numpy as np
import pymupdf

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def make_sample_pdf(path: Path, words_with_positions: Iterable[Tuple[str, Tuple[float, float]]]) -> Path:
    doc = pymupdf.open()
    page = doc.new_page(width=400, height=400)
    for text, pos in words_with_positions:
        page.insert_text(pos, text, fontsize=14)
    doc.save(str(path))
    doc.close()
    return path


def make_multipage_pdf(path: Path, pages_words: Iterable[Iterable[Tuple[str, Tuple[float, float]]]]) -> Path:
    doc = pymupdf.open()
    for page_words in pages_words:
        page = doc.new_page(width=400, height=400)
        for text, pos in page_words:
            page.insert_text(pos, text, fontsize=14)
    doc.save(str(path))
    doc.close()
    return path


def make_wav(path: Path, duration_s: float = 0.1, sample_rate: int = 22050) -> Path:
    n_samples = int(duration_s * sample_rate)
    samples = (np.sin(2 * np.pi * 440 * np.arange(n_samples) / sample_rate) * 16000).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(samples.tobytes())
    return path
