import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
_BACKEND_ENV_FILE = Path(__file__).resolve().parents[2] / ".env"
_FRONTEND_ROOT = _PROJECT_ROOT / "frontend"
_REPOSITORY_STORAGE_ROOTS = (
    _PROJECT_ROOT / "backend" / "data",
    _PROJECT_ROOT / "uploads",
)


def load_backend_environment() -> None:
    load_dotenv(dotenv_path=_BACKEND_ENV_FILE, override=False)


load_backend_environment()


def _read_origins(value: str) -> list[str]:
    return [origin.strip() for origin in value.split(",") if origin.strip()]


def _is_within(path: Path, parent: Path) -> bool:
    try:
        path.relative_to(parent)
        return True
    except ValueError:
        return False


def validate_document_storage_dir(path: Path | str) -> Path:
    resolved = Path(path).expanduser().resolve()
    frontend_root = _FRONTEND_ROOT.resolve()
    if _is_within(resolved, frontend_root):
        raise ValueError("DOCUMENT_STORAGE_DIR must be outside the frontend directory.")

    repository_root = _PROJECT_ROOT.resolve()
    if _is_within(resolved, repository_root) and not any(
        _is_within(resolved, allowed_root.resolve())
        for allowed_root in _REPOSITORY_STORAGE_ROOTS
    ):
        raise ValueError(
            "DOCUMENT_STORAGE_DIR inside the repository must use an ignored data directory."
        )
    return resolved


def _read_positive_int(name: str, default: int) -> int:
    value = int(os.getenv(name, str(default)))
    if value < 1:
        raise ValueError(f"{name} must be a positive integer.")
    return value


def _read_non_negative_int(name: str, default: int) -> int:
    value = int(os.getenv(name, str(default)))
    if value < 0:
        raise ValueError(f"{name} must be a non-negative integer.")
    return value


def _read_bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    normalized = value.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"{name} must be a boolean value.")


def _read_confidence_threshold() -> float:
    value = float(os.getenv("OCR_MIN_CONFIDENCE", "60"))
    if not 0 <= value <= 100:
        raise ValueError("OCR_MIN_CONFIDENCE must be between 0 and 100.")
    return value


@dataclass(frozen=True)
class Settings:
    app_name: str
    api_prefix: str
    frontend_origins: list[str]
    max_upload_size_mb: int
    max_pdf_pages: int
    document_storage_dir: Path
    document_retention_days: int
    ocr_enabled: bool
    tesseract_cmd: str
    ocr_language: str
    ocr_render_dpi: int
    ocr_max_page_pixels: int
    ocr_page_timeout_seconds: int
    ocr_min_confidence: float
    page_preview_dpi: int
    max_page_preview_pixels: int

    @property
    def max_upload_size_bytes(self) -> int:
        return self.max_upload_size_mb * 1024 * 1024


settings = Settings(
    app_name=os.getenv("APP_NAME", "AI Exam Memorization Assistant API"),
    api_prefix=os.getenv("API_PREFIX", "/api"),
    frontend_origins=_read_origins(
        os.getenv(
            "FRONTEND_ORIGINS",
            "http://localhost:5173,http://127.0.0.1:5173",
        )
    ),
    max_upload_size_mb=_read_positive_int("MAX_UPLOAD_SIZE_MB", 20),
    max_pdf_pages=_read_positive_int("MAX_PDF_PAGES", 500),
    document_storage_dir=validate_document_storage_dir(
        os.getenv(
            "DOCUMENT_STORAGE_DIR",
            str(Path(__file__).resolve().parents[2] / "data" / "documents"),
        )
    ),
    document_retention_days=_read_non_negative_int("DOCUMENT_RETENTION_DAYS", 90),
    ocr_enabled=_read_bool("OCR_ENABLED", True),
    tesseract_cmd=os.getenv("TESSERACT_CMD", "tesseract").strip(),
    ocr_language=os.getenv("OCR_LANGUAGE", "eng").strip(),
    ocr_render_dpi=_read_positive_int("OCR_RENDER_DPI", 300),
    ocr_max_page_pixels=_read_positive_int("OCR_MAX_PAGE_PIXELS", 40_000_000),
    ocr_page_timeout_seconds=_read_positive_int("OCR_PAGE_TIMEOUT_SECONDS", 30),
    ocr_min_confidence=_read_confidence_threshold(),
    page_preview_dpi=_read_positive_int("PAGE_PREVIEW_DPI", 120),
    max_page_preview_pixels=_read_positive_int("MAX_PAGE_PREVIEW_PIXELS", 8_000_000),
)
