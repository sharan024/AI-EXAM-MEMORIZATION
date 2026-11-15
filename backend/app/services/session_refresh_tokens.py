from collections.abc import Callable
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.crypto import (
    AES256GCMService,
    EncryptedComponents,
    InvalidEncryptedPayload,
)
from app.core.database import get_session_factory
from app.core.key_provider import KeyProvider, create_key_provider
from app.models.app_session import AppSession

_REFRESH_TOKEN_PURPOSE = "supabase-refresh-token"


class SessionRefreshTokenError(RuntimeError):
    pass


class InvalidSessionRefreshTokenInput(SessionRefreshTokenError):
    pass


class SessionNotFoundError(SessionRefreshTokenError):
    pass


class SessionNotActiveError(SessionRefreshTokenError):
    pass


class RefreshTokenNotStoredError(SessionRefreshTokenError):
    pass


class RefreshTokenDataError(SessionRefreshTokenError):
    pass


class RefreshTokenDecryptionError(SessionRefreshTokenError):
    pass


class SessionRefreshTokenService:
    def __init__(
        self,
        *,
        session_factory: Callable[[], Session] | None = None,
        key_provider: KeyProvider | None = None,
        encryption_key_version: str | None = None,
    ) -> None:
        crypto_settings = settings.crypto
        provider = (
            key_provider
            if key_provider is not None
            else create_key_provider(crypto_settings)
        )
        self._session_factory = (
            session_factory if session_factory is not None else get_session_factory()
        )
        self._cipher = AES256GCMService(
            provider,
            encryption_key_version
            if encryption_key_version is not None
            else crypto_settings.active_encryption_key_version,
        )

    def store(
        self,
        session_id: UUID,
        user_id: UUID,
        refresh_token: str,
    ) -> None:
        self._validate_identifiers(session_id, user_id)
        if not isinstance(refresh_token, str) or not refresh_token:
            raise InvalidSessionRefreshTokenInput(
                "Refresh token must be a non-empty string."
            )
        try:
            plaintext = refresh_token.encode("utf-8")
        except UnicodeEncodeError:
            raise InvalidSessionRefreshTokenInput(
                "Refresh token must be valid UTF-8 text."
            ) from None

        encrypted = self._cipher.encrypt_components(
            plaintext,
            purpose=_REFRESH_TOKEN_PURPOSE,
            session_id=session_id,
            user_id=user_id,
        )
        with self._session_factory() as session:
            with session.begin():
                result = session.execute(
                    update(AppSession)
                    .where(
                        AppSession.id == session_id,
                        AppSession.user_id == user_id,
                        AppSession.status == "active",
                    )
                    .values(
                        refresh_token_ciphertext=encrypted.ciphertext,
                        refresh_token_nonce=encrypted.nonce,
                        encryption_key_version=encrypted.key_version,
                    )
                )
                if result.rowcount != 1:
                    status = session.scalar(
                        select(AppSession.status).where(
                            AppSession.id == session_id,
                            AppSession.user_id == user_id,
                        )
                    )
                    if status is None:
                        raise SessionNotFoundError("Application session was not found.")
                    raise SessionNotActiveError(
                        "Refresh tokens can only be stored for active sessions."
                    )

    def retrieve(self, session_id: UUID, user_id: UUID) -> str:
        self._validate_identifiers(session_id, user_id)
        with self._session_factory() as session:
            record = session.execute(
                select(
                    AppSession.status,
                    AppSession.refresh_token_ciphertext,
                    AppSession.refresh_token_nonce,
                    AppSession.encryption_key_version,
                ).where(
                    AppSession.id == session_id,
                    AppSession.user_id == user_id,
                )
            ).one_or_none()
            if record is None:
                raise SessionNotFoundError("Application session was not found.")
            status, ciphertext, nonce, key_version = record

        if status != "active":
            raise SessionNotActiveError(
                "Refresh tokens are unavailable for inactive sessions."
            )
        encrypted = self._validate_encrypted_fields(ciphertext, nonce, key_version)
        try:
            plaintext = self._cipher.decrypt_components(
                encrypted,
                purpose=_REFRESH_TOKEN_PURPOSE,
                session_id=session_id,
                user_id=user_id,
            )
        except InvalidEncryptedPayload:
            raise RefreshTokenDecryptionError(
                "Stored refresh token authentication failed."
            ) from None
        try:
            token = plaintext.decode("utf-8")
        except UnicodeDecodeError:
            raise RefreshTokenDecryptionError(
                "Stored refresh token is not valid UTF-8 text."
            ) from None
        if not token:
            raise RefreshTokenDataError("Stored refresh token is empty.")
        return token

    def clear(self, session_id: UUID, user_id: UUID) -> None:
        self._validate_identifiers(session_id, user_id)
        with self._session_factory() as session:
            with session.begin():
                result = session.execute(
                    update(AppSession)
                    .where(
                        AppSession.id == session_id,
                        AppSession.user_id == user_id,
                    )
                    .values(
                        refresh_token_ciphertext=None,
                        refresh_token_nonce=None,
                        encryption_key_version=None,
                    )
                )
                if result.rowcount != 1:
                    raise SessionNotFoundError("Application session was not found.")

    @staticmethod
    def _validate_identifiers(session_id: UUID, user_id: UUID) -> None:
        if not isinstance(session_id, UUID) or not isinstance(user_id, UUID):
            raise InvalidSessionRefreshTokenInput(
                "Session and user identifiers must be UUID values."
            )

    @staticmethod
    def _validate_encrypted_fields(
        ciphertext: object,
        nonce: object,
        key_version: object,
    ) -> EncryptedComponents:
        if ciphertext is None and nonce is None and key_version is None:
            raise RefreshTokenNotStoredError(
                "No refresh token is stored for this session."
            )
        if (
            not isinstance(ciphertext, bytes)
            or not isinstance(nonce, bytes)
            or not isinstance(key_version, str)
            or not key_version
            or len(nonce) != 12
        ):
            raise RefreshTokenDataError(
                "Stored refresh token fields are incomplete or malformed."
            )
        return EncryptedComponents(ciphertext, nonce, key_version)
