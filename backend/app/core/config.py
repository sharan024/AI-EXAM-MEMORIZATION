import os
from dataclasses import dataclass
from pathlib import Path


def _read_origins(value: str) -> list[str]:
    return [origin.strip() for origin in value.split(",") if origin.strip()]


def _read_positive_int(name: str, default: int) -> int:
    value = int(os.getenv(name, str(default)))
    if value < 1:
        raise ValueError(f"{name} must be a positive integer.")
    return value


@dataclass(frozen=True)
class Settings:
    app_name: str
    api_prefix: str
    frontend_origins: list[str]
    max_upload_size_mb: int
    max_pdf_pages: int
    document_storage_dir: Path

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
    document_storage_dir=Path(
        os.getenv(
            "DOCUMENT_STORAGE_DIR",
            str(Path(__file__).resolve().parents[2] / "data" / "documents"),
        )
    ).expanduser().resolve(),
)
