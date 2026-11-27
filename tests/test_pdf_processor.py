from paper_animator.core import PDFProcessor
from tests.helpers import make_multipage_pdf, make_sample_pdf


def test_pdf_processor_center_and_edge_matches(tmp_path):
    pdf_path = make_sample_pdf(
        tmp_path / "sample.pdf",
        [("Target", (5, 18)), ("Target", (180, 200))],
    )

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


def test_pdf_processor_selective_indices_and_max_frames(tmp_path):
    pdf_path = make_multipage_pdf(
        tmp_path / "multi.pdf",
        [
            [("Attention is all you need", (40, 100))],
            [("Self attention layer", (40, 100)), ("Multi-head attention", (40, 180))],
        ],
    )

    processor = PDFProcessor()
    limited = processor.get_frames(
        [str(pdf_path)],
        "attention",
        {"preview_mode": True, "orientation": "16:9"},
        max_frames=2,
    )
    assert len(limited) == 2

    indexed = processor.get_frames(
        [str(pdf_path)],
        "attention",
        {"preview_mode": True, "orientation": "16:9"},
        frame_indices=[1, 2],
    )
    assert len(indexed) == 2


def test_pdf_processor_search_report(tmp_path):
    pdf_path = make_multipage_pdf(
        tmp_path / "search.pdf",
        [
            [("Attention mechanisms improve recall", (30, 100))],
            [("Scaled dot-product attention", (30, 120)), ("Another attention block", (30, 200))],
        ],
    )

    processor = PDFProcessor()
    result = processor.search_pdfs([str(pdf_path)], "attention", max_matches=2, context_chars=80)
    assert result.total_matches == 3
    assert result.truncated is True
    assert len(result.matches) == 2
    assert result.matches[0].page == 1
    assert result.matches[1].page == 2
    assert "attention" in result.matches[0].context.lower()
    assert len(result.matches[0].bbox) == 4


def test_pdf_processor_search_context_centers_around_match(tmp_path):
    pdf_path = make_sample_pdf(
        tmp_path / "longline.pdf",
        [("prefix words before the target keyword needle in a much longer line", (20, 120))],
    )
    processor = PDFProcessor()
    result = processor.search_pdfs([str(pdf_path)], "needle", context_chars=36)
    assert result.total_matches == 1
    assert "needle" in result.matches[0].context.lower()


def test_pdf_processor_custom_order_and_zoom(tmp_path):
    import numpy as np

    pdf_path = make_sample_pdf(
        tmp_path / "zoom.pdf",
        [("First keyword", (40, 80)), ("Second keyword", (120, 240))],
    )
    processor = PDFProcessor()
    tight = processor.get_frames(
        [str(pdf_path)],
        "keyword",
        {"preview_mode": True, "orientation": "16:9", "zoom": 2.5},
        frame_indices=[1, 0],
    )
    wide = processor.get_frames(
        [str(pdf_path)],
        "keyword",
        {"preview_mode": True, "orientation": "16:9", "zoom": 6.0},
        frame_indices=[0, 1],
    )
    assert len(tight) == 2 and len(wide) == 2
    assert not np.array_equal(np.asarray(tight[0]), np.asarray(wide[1]))

