from typing import Protocol


class OCRProvider(Protocol):
    """Interface for a future OCR adapter; no OCR engine is included."""

    def extract_text(self, page_image: bytes) -> str:
        """Return recognized text for one rendered PDF page."""
