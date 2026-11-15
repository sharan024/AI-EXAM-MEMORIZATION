from pathlib import Path
import os

import pytest
from sqlalchemy import text

from app.core import config
from app.core.database import get_database_url, get_engine


def test_backend_environment_file_path_is_backend_root() -> None:
    assert config._BACKEND_ENV_FILE == Path(__file__).resolve().parents[1] / ".env"


def test_database_url_loads_from_backend_environment_file(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    env_file = tmp_path / "backend" / ".env"
    env_file.parent.mkdir()
    env_file.write_text("DATABASE_URL=postgresql://localhost/from_file\n", encoding="utf-8")
    monkeypatch.setattr(config, "_BACKEND_ENV_FILE", env_file)
    monkeypatch.delenv("DATABASE_URL", raising=False)

    assert get_database_url().database == "from_file"


def test_process_database_url_takes_precedence(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    env_file = tmp_path / "backend" / ".env"
    env_file.parent.mkdir()
    env_file.write_text("DATABASE_URL=postgresql://localhost/from_file\n", encoding="utf-8")
    monkeypatch.setattr(config, "_BACKEND_ENV_FILE", env_file)
    monkeypatch.setenv("DATABASE_URL", "postgresql://localhost/from_process")

    assert get_database_url().database == "from_process"


def test_missing_database_url_fails_when_database_is_requested(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setattr(config, "_BACKEND_ENV_FILE", tmp_path / "missing.env")
    monkeypatch.delenv("DATABASE_URL", raising=False)

    with pytest.raises(RuntimeError, match="DATABASE_URL must be set to access PostgreSQL"):
        get_database_url()


@pytest.mark.skipif(
    not os.getenv("DATABASE_URL"),
    reason="DATABASE_URL is unset; PostgreSQL connectivity test skipped.",
)
def test_postgresql_connection_without_schema_changes() -> None:
    with get_engine().connect() as connection:
        assert connection.scalar(text("SELECT 1")) == 1
