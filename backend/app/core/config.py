import os
from dataclasses import dataclass


def _read_origins(value: str) -> list[str]:
    return [origin.strip() for origin in value.split(",") if origin.strip()]


@dataclass(frozen=True)
class Settings:
    app_name: str
    api_prefix: str
    frontend_origins: list[str]


settings = Settings(
    app_name=os.getenv("APP_NAME", "AI Exam Memorization Assistant API"),
    api_prefix=os.getenv("API_PREFIX", "/api"),
    frontend_origins=_read_origins(
        os.getenv(
            "FRONTEND_ORIGINS",
            "http://localhost:5173,http://127.0.0.1:5173",
        )
    ),
)
