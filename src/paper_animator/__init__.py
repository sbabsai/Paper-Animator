"""Paper Animator - Convert PDF text occurrences into animated videos."""

__version__ = "2.1.0"

from .config import ConfigManager, QuickCommandConfig
from .core import EffectsProcessor, PDFProcessor, SearchResult, VideoRenderer

__all__ = [
    "ConfigManager",
    "EffectsProcessor",
    "PDFProcessor",
    "QuickCommandConfig",
    "SearchResult",
    "VideoRenderer",
    "__version__",
]
