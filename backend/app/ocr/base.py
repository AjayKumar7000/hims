"""OCR provider interface.

To add a new OCR engine: subclass `OCRProvider`, implement `extract`, and
register it in `app/ocr/factory.py`. Then set HIMS_OCR_PROVIDER to its name.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field

from PIL import Image


@dataclass
class OCRResultData:
    text: str
    confidence: float | None = None  # 0..1, None if the engine can't tell
    low_confidence_words: list[str] = field(default_factory=list)


class OCRProvider(ABC):
    name: str = "base"

    @abstractmethod
    def extract(self, image: Image.Image) -> OCRResultData:
        """Read the text from one page image."""

    def is_available(self) -> tuple[bool, str]:
        """Return (ok, message) — used by the health check and setup script."""
        return True, "ok"


class OCRUnavailable(RuntimeError):
    """The engine is not installed / not running. The job will be retried."""
