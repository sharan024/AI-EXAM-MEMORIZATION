from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
import secrets
import sqlite3
from uuid import UUID, uuid4

from sqlalchemy import create_engine, event, select, text, update
from sqlalchemy.dialects.postgresql import BYTEA
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session, sessionmaker

import pytest

from app.core.crypto import EncryptedComponents
from app.core.key_provider import KeyNotFoundError, KeyPurpose
from app.models.app_session import AppSession
from app.services.session_refresh_tokens import (
    InvalidSessionRefreshTokenInput,
    RefreshTokenDataError,
    RefreshTokenDecryptionError,
    RefreshTokenNotStoredError,
    SessionNotActiveError,
    SessionNotFoundError,
    SessionRefreshTokenService,
)

_KEY_VERSION = "test-v1"
_REFRESH_TOKEN = "disposable-supabase-refresh-token"


@compiles(BYTEA, "sqlite")
def compile_bytea_for_sqlite(type_: BYTEA, compiler: object, **kwargs: object) -> str:
    _ = type_, compiler, kwargs
    return "BLOB"


class MemoryKeyProvider:
    def __init__(self) -> None:
        self.keys: dict[tuple[KeyPurpose, str], bytes] = {
            (KeyPurpose.SESSION_ENCRYPTION, _KEY_VERSION): bytes(range(32))
        }

    def create_key(self, purpose: KeyPurpose, version: str) -> None:
        if (purpose, version) in self.keys:
            raise ValueError("Test key already exists.")
        self.keys[(purpose, version)] = secrets.token_bytes(32)

    def get_key(self, purpose: KeyPurpose, version: str) -> bytes:
        try:
            return self.keys[(purpose, version)]
        except KeyError:
            raise KeyNotFoundError("Test key not found.") from None

    def list_versions(self, purpose: KeyPurpose) -> frozenset[str]:
        return frozenset(
            version for key_purpose, version in self.keys if key_purpose == purpose
        )


@pytest.fixture
def database() -> Iterator[tuple[Engine, sessionmaker[Session]]]:
    engine = create_engine(
        "sqlite://",
        execution_options={"schema_translate_map": {"app": None}},
    )

    @event.listens_for(engine, "connect")
    def register_sqlite_functions(connection: sqlite3.Connection, record: object) -> None:
        _ = record
        connection.create_function(
            "octet_length",
            1,
            lambda value: len(value) if value is not None else None,
        )
        connection.execute("PRAGMA foreign_keys = ON")

    with engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE user_profiles (id CHAR(32) PRIMARY KEY)"
        )
        AppSession.__table__.create(connection)

    factory = sessionmaker(bind=engine, expire_on_commit=False)
    yield engine, factory
    engine.dispose()


@pytest.fixture
def crypto_provider() -> MemoryKeyProvider:
    return MemoryKeyProvider()


def make_service(
    factory: sessionmaker[Session],
    provider: MemoryKeyProvider,
) -> SessionRefreshTokenService:
    return SessionRefreshTokenService(
        session_factory=factory,
        key_provider=provider,
        encryption_key_version=_KEY_VERSION,
    )


def create_session(
    factory: sessionmaker[Session],
    *,
    session_id: UUID | None = None,
    user_id: UUID | None = None,
    status: str = "active",
) -> tuple[UUID, UUID]:
    session_id = session_id or uuid4()
    user_id = user_id or uuid4()
    now = datetime.now(timezone.utc)
    with factory() as session:
        with session.begin():
            session.execute(
                text("INSERT OR IGNORE INTO user_profiles (id) VALUES (:id)"),
                {"id": user_id.hex},
            )
            session.add(
                AppSession(
                    id=session_id,
                    user_id=user_id,
                    cookie_token_hash=secrets.token_bytes(32),
                    status=status,
                    last_activity_at=now,
                    idle_expires_at=now + timedelta(hours=12),
                    expires_at=now + timedelta(days=30),
                    revoked_at=now if status == "revoked" else None,
                )
            )
    return session_id, user_id


def stored_fields(
    factory: sessionmaker[Session],
    session_id: UUID,
) -> tuple[bytes | None, bytes | None, str | None]:
    with factory() as session:
        return session.execute(
            select(
                AppSession.refresh_token_ciphertext,
                AppSession.refresh_token_nonce,
                AppSession.encryption_key_version,
            ).where(AppSession.id == session_id)
        ).one()


def test_store_persists_only_encrypted_fields(
    database: tuple[Engine, sessionmaker[Session]],
    crypto_provider: MemoryKeyProvider,
) -> None:
    _, factory = database
    session_id, user_id = create_session(factory)
    service = make_service(factory, crypto_provider)

    service.store(session_id, user_id, _REFRESH_TOKEN)

    ciphertext, nonce, key_version = stored_fields(factory, session_id)
    assert ciphertext is not None
    assert nonce is not None and len(nonce) == 12
    assert key_version == _KEY_VERSION
    assert _REFRESH_TOKEN.encode() not in ciphertext


def test_retrieve_returns_original_token_for_owning_active_session(
    database: tuple[Engine, sessionmaker[Session]],
    crypto_provider: MemoryKeyProvider,
) -> None:
    _, factory = database
    session_id, user_id = create_session(factory)
    service = make_service(factory, crypto_provider)
    service.store(session_id, user_id, _REFRESH_TOKEN)

    assert service.retrieve(session_id, user_id) == _REFRESH_TOKEN


def test_token_copied_to_another_session_fails_session_aad(
    database: tuple[Engine, sessionmaker[Session]],
    crypto_provider: MemoryKeyProvider,
) -> None:
    _, factory = database
    user_id = uuid4()
    original_id, _ = create_session(factory, user_id=user_id)
    other_id, _ = create_session(factory, user_id=user_id)
    service = make_service(factory, crypto_provider)
    service.store(original_id, user_id, _REFRESH_TOKEN)
    ciphertext, nonce, version = stored_fields(factory, original_id)

    with factory() as session:
        with session.begin():
            session.execute(
                update(AppSession)
                .where(AppSession.id == other_id)
                .values(
                    refresh_token_ciphertext=ciphertext,
                    refresh_token_nonce=nonce,
                    encryption_key_version=version,
                )
            )

    with pytest.raises(RefreshTokenDecryptionError):
        service.retrieve(other_id, user_id)


def test_token_copied_to_another_user_fails_user_aad(
    database: tuple[Engine, sessionmaker[Session]],
    crypto_provider: MemoryKeyProvider,
) -> None:
    _, factory = database
    original_id, original_user = create_session(factory)
    other_id, other_user = create_session(factory)
    service = make_service(factory, crypto_provider)
    service.store(original_id, original_user, _REFRESH_TOKEN)
    ciphertext, nonce, version = stored_fields(factory, original_id)

    with factory() as session:
        with session.begin():
            session.execute(
                update(AppSession)
                .where(AppSession.id == other_id)
                .values(
                    refresh_token_ciphertext=ciphertext,
                    refresh_token_nonce=nonce,
                    encryption_key_version=version,
                )
            )

    with pytest.raises(RefreshTokenDecryptionError):
        service.retrieve(other_id, other_user)


def test_modified_ciphertext_fails_authentication(
    database: tuple[Engine, sessionmaker[Session]],
    crypto_provider: MemoryKeyProvider,
) -> None:
    _, factory = database
    session_id, user_id = create_session(factory)
    service = make_service(factory, crypto_provider)
    service.store(session_id, user_id, _REFRESH_TOKEN)
    ciphertext, _, _ = stored_fields(factory, session_id)
    assert ciphertext is not None
    altered = bytes([ciphertext[0] ^ 1]) + ciphertext[1:]

    with factory() as session:
        with session.begin():
            session.execute(
                update(AppSession)
                .where(AppSession.id == session_id)
                .values(refresh_token_ciphertext=altered)
            )

    with pytest.raises(RefreshTokenDecryptionError):
        service.retrieve(session_id, user_id)


def test_missing_token_fields_fail_safely(
    database: tuple[Engine, sessionmaker[Session]],
    crypto_provider: MemoryKeyProvider,
) -> None:
    _, factory = database
    session_id, user_id = create_session(factory)
    service = make_service(factory, crypto_provider)

    with pytest.raises(RefreshTokenNotStoredError):
        service.retrieve(session_id, user_id)


@pytest.mark.parametrize(
    ("ciphertext", "nonce", "key_version"),
    [
        (b"encrypted", None, _KEY_VERSION),
        (b"encrypted", b"n" * 12, None),
        (b"encrypted", b"n" * 11, _KEY_VERSION),
    ],
)
def test_inconsistent_or_malformed_encrypted_fields_fail_safely(
    database: tuple[Engine, sessionmaker[Session]],
    crypto_provider: MemoryKeyProvider,
    ciphertext: bytes,
    nonce: bytes | None,
    key_version: str | None,
) -> None:
    _, factory = database
    service = make_service(factory, crypto_provider)

    with pytest.raises(RefreshTokenDataError):
        service._validate_encrypted_fields(ciphertext, nonce, key_version)


@pytest.mark.parametrize("status", ["revoked", "reauth_required"])
def test_inactive_sessions_cannot_retrieve_refresh_tokens(
    database: tuple[Engine, sessionmaker[Session]],
    crypto_provider: MemoryKeyProvider,
    status: str,
) -> None:
    _, factory = database
    session_id, user_id = create_session(factory, status=status)
    service = make_service(factory, crypto_provider)

    with pytest.raises(SessionNotActiveError):
        service.retrieve(session_id, user_id)


def test_clear_removes_all_encrypted_fields(
    database: tuple[Engine, sessionmaker[Session]],
    crypto_provider: MemoryKeyProvider,
) -> None:
    _, factory = database
    session_id, user_id = create_session(factory)
    service = make_service(factory, crypto_provider)
    service.store(session_id, user_id, _REFRESH_TOKEN)

    service.clear(session_id, user_id)

    assert stored_fields(factory, session_id) == (None, None, None)
    with pytest.raises(RefreshTokenNotStoredError):
        service.retrieve(session_id, user_id)


def test_database_update_failure_keeps_previous_token_fields(
    database: tuple[Engine, sessionmaker[Session]],
    crypto_provider: MemoryKeyProvider,
) -> None:
    engine, factory = database
    session_id, user_id = create_session(factory)
    service = make_service(factory, crypto_provider)
    service.store(session_id, user_id, _REFRESH_TOKEN)
    original_fields = stored_fields(factory, session_id)
    fail_update = True

    def raise_on_update(
        connection: object,
        cursor: object,
        statement: str,
        parameters: object,
        context: object,
        executemany: bool,
    ) -> None:
        nonlocal fail_update
        _ = connection, cursor, parameters, context, executemany
        normalized_statement = statement.lstrip().upper()
        if (
            fail_update
            and normalized_statement.startswith("UPDATE")
            and "APP_SESSIONS" in normalized_statement
        ):
            fail_update = False
            raise RuntimeError("Simulated database write failure.")

    event.listen(engine, "before_cursor_execute", raise_on_update)
    try:
        with pytest.raises(RuntimeError, match="Simulated database write failure"):
            service.store(session_id, user_id, "another-disposable-token")
    finally:
        event.remove(engine, "before_cursor_execute", raise_on_update)

    assert stored_fields(factory, session_id) == original_fields
    assert service.retrieve(session_id, user_id) == _REFRESH_TOKEN


def test_model_constraints_accept_service_fields_and_reject_invalid_nonce(
    database: tuple[Engine, sessionmaker[Session]],
    crypto_provider: MemoryKeyProvider,
) -> None:
    _, factory = database
    session_id, user_id = create_session(factory)
    service = make_service(factory, crypto_provider)
    service.store(session_id, user_id, _REFRESH_TOKEN)
    ciphertext, nonce, version = stored_fields(factory, session_id)
    assert ciphertext is not None and nonce is not None and version is not None
    assert len(nonce) == 12

    with factory() as session:
        with pytest.raises(IntegrityError):
            with session.begin():
                session.execute(
                    update(AppSession)
                    .where(AppSession.id == session_id)
                    .values(refresh_token_nonce=b"short")
                )

    assert service.retrieve(session_id, user_id) == _REFRESH_TOKEN


def test_unknown_key_version_fails_closed(
    database: tuple[Engine, sessionmaker[Session]],
    crypto_provider: MemoryKeyProvider,
) -> None:
    _, factory = database
    session_id, user_id = create_session(factory)
    service = make_service(factory, crypto_provider)
    service.store(session_id, user_id, _REFRESH_TOKEN)
    crypto_provider.keys.pop((KeyPurpose.SESSION_ENCRYPTION, _KEY_VERSION))

    with pytest.raises(KeyNotFoundError):
        service.retrieve(session_id, user_id)


@pytest.mark.parametrize(
    ("session_id", "user_id"),
    [
        ("not-a-uuid", uuid4()),
        (uuid4(), "not-a-uuid"),
    ],
)
def test_invalid_identifiers_are_rejected(
    database: tuple[Engine, sessionmaker[Session]],
    crypto_provider: MemoryKeyProvider,
    session_id: UUID | str,
    user_id: UUID | str,
) -> None:
    _, factory = database
    service = make_service(factory, crypto_provider)

    with pytest.raises(InvalidSessionRefreshTokenInput):
        service.retrieve(session_id, user_id)  # type: ignore[arg-type]


def test_wrong_user_is_reported_as_session_not_found(
    database: tuple[Engine, sessionmaker[Session]],
    crypto_provider: MemoryKeyProvider,
) -> None:
    _, factory = database
    session_id, user_id = create_session(factory)
    service = make_service(factory, crypto_provider)

    with pytest.raises(SessionNotFoundError):
        service.retrieve(session_id, uuid4())

    with pytest.raises(SessionNotFoundError):
        service.store(session_id, uuid4(), _REFRESH_TOKEN)
