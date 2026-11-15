import csv
import io
import statistics
import subprocess
from dataclasses import dataclass
from typing import Protocol


class OCRProcessingError(Exception):
    """Raised when an OCR provider cannot process a rendered page."""


@dataclass(frozen=True)
class OCRResult:
    text: str
    average_confidence: float | None
    word_count: int
    low_confidence_word_count: int


class OCRProvider(Protocol):
    """Interface for replaceable page OCR providers."""

    name: str

    def extract_text(self, page_image: bytes) -> OCRResult:
        """Return recognized text and confidence details for one page."""


class TesseractOCRProvider:
    name = "tesseract"

    def __init__(
        self,
        command: str,
        language: str,
        timeout_seconds: int,
        minimum_confidence: float,
    ) -> None:
        self.command = command
        self.language = language
        self.timeout_seconds = timeout_seconds
        self.minimum_confidence = minimum_confidence

    def extract_text(self, page_image: bytes) -> OCRResult:
        try:
            result = subprocess.run(
                [
                    self.command,
                    "stdin",
                    "stdout",
                    "-l",
                    self.language,
                    "--psm",
                    "1",
                    "tsv",
                ],
                input=page_image,
                capture_output=True,
                timeout=self.timeout_seconds,
                check=False,
            )
        except FileNotFoundError as exc:
            raise OCRProcessingError(
                "Tesseract was not found. Check the TESSERACT_CMD setting."
            ) from exc
        except subprocess.TimeoutExpired as exc:
            raise OCRProcessingError("OCR timed out while processing this page.") from exc
        except OSError as exc:
            raise OCRProcessingError("Tesseract could not process this page.") from exc

        if result.returncode != 0:
            raise OCRProcessingError("Tesseract could not process this page.")

        try:
            output = result.stdout.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise OCRProcessingError("Tesseract returned unreadable OCR data.") from exc

        reader = csv.DictReader(io.StringIO(output), delimiter="\t")
        required_columns = {"block_num", "par_num", "line_num", "conf", "text"}
        if reader.fieldnames is None or not required_columns.issubset(reader.fieldnames):
            raise OCRProcessingError("Tesseract returned an invalid OCR result.")

        lines: dict[tuple[str, str, str], list[str]] = {}
        confidences: list[float] = []
        word_count = 0
        for row in reader:
            text = (row.get("text") or "").strip()
            if not text:
                continue
            key = (
                row.get("block_num", ""),
                row.get("par_num", ""),
                row.get("line_num", ""),
            )
            lines.setdefault(key, []).append(text)
            word_count += 1
            try:
                confidence = float(row.get("conf", ""))
            except (KeyError, TypeError, ValueError):
                continue
            if confidence < 0:
                continue

            confidences.append(confidence)

        extracted_text = "\n".join(" ".join(words) for words in lines.values())
        average_confidence = (
            statistics.fmean(confidences) if confidences else None
        )
        low_confidence_word_count = sum(
            confidence < self.minimum_confidence for confidence in confidences
        )
        return OCRResult(
            text=extracted_text,
            average_confidence=average_confidence,
            word_count=word_count,
            low_confidence_word_count=low_confidence_word_count,
        )
