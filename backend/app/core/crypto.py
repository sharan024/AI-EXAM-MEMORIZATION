import base64
import hashlib
import hmac
import json
import re
import secrets
from dataclasses import dataclass
from uuid import UUID

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.key_provider import (
    KeyMaterialError,
    KeyProvider,
    KeyPurpose,
)

_KEY_VERSION_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,32}$")
_AES_KEY_BYTES = 32
_AES_NONCE_BYTES = 12
_AES_TAG_BYTES = 16
_ENCRYPTED_PAYLOAD_PREFIX = "SWAE1"
_CSRF_PAYLOAD_PREFIX = "SWCS1"


@dataclass(frozen=True)
class EncryptedComponents:
    ciphertext: bytes
    nonce: bytes
    key_version: str


class InvalidEncryptedPayload(ValueError):
    pass


class InvalidSignedMessage(ValueError):
    pass


def _validate_version(version: str) -> None:
    if not _KEY_VERSION_PATTERN.fullmatch(version):
        raise ValueError("Key version has an invalid format.")


def _validate_key(key: bytes, purpose: KeyPurpose) -> None:
    if len(key) != _AES_KEY_BYTES:
        raise KeyMaterialError(
            f"{purpose.value} key material must contain exactly 32 bytes."
        )


def _encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _decode(value: str) -> bytes:
    try:
        padded = value + "=" * (-len(value) % 4)
        return base64.b64decode(padded, altchars=b"-_", validate=True)
    except (ValueError, base64.binascii.Error):
        raise ValueError("Payload has invalid base64 encoding.") from None


def _associated_data(
    purpose: str,
    session_id: UUID,
    user_id: UUID,
    key_version: str,
) -> bytes:
    if not purpose or len(purpose) > 128:
        raise ValueError("Encryption purpose must contain 1-128 characters.")
    canonical = [
        1,
        purpose,
        str(session_id),
        str(user_id),
        key_version,
    ]
    return json.dumps(canonical, ensure_ascii=True, separators=(",", ":")).encode(
        "utf-8"
    )


class AES256GCMService:
    def __init__(self, key_provider: KeyProvider, active_key_version: str) -> None:
        _validate_version(active_key_version)
        self._key_provider = key_provider
        self._active_key_version = active_key_version

    def encrypt(
        self,
        plaintext: bytes,
        *,
        purpose: str,
        session_id: UUID,
        user_id: UUID,
    ) -> str:
        encrypted = self.encrypt_components(
            plaintext,
            purpose=purpose,
            session_id=session_id,
            user_id=user_id,
        )
        return ".".join(
            (
                _ENCRYPTED_PAYLOAD_PREFIX,
                encrypted.key_version,
                _encode(encrypted.nonce),
                _encode(encrypted.ciphertext),
            )
        )

    def encrypt_components(
        self,
        plaintext: bytes,
        *,
        purpose: str,
        session_id: UUID,
        user_id: UUID,
    ) -> EncryptedComponents:
        version = self._active_key_version
        key = self._key_provider.get_key(KeyPurpose.SESSION_ENCRYPTION, version)
        _validate_key(key, KeyPurpose.SESSION_ENCRYPTION)
        nonce = secrets.token_bytes(_AES_NONCE_BYTES)
        aad = _associated_data(purpose, session_id, user_id, version)
        encrypted = AESGCM(key).encrypt(nonce, plaintext, aad)
        return EncryptedComponents(encrypted, nonce, version)

    def decrypt(
        self,
        payload: str,
        *,
        purpose: str,
        session_id: UUID,
        user_id: UUID,
    ) -> bytes:
        try:
            prefix, version, encoded_nonce, encoded_ciphertext = payload.split(".")
            if prefix != _ENCRYPTED_PAYLOAD_PREFIX:
                raise ValueError
            _validate_version(version)
            nonce = _decode(encoded_nonce)
            encrypted = _decode(encoded_ciphertext)
        except (AttributeError, ValueError):
            raise InvalidEncryptedPayload("Encrypted payload is malformed.") from None

        return self.decrypt_components(
            EncryptedComponents(encrypted, nonce, version),
            purpose=purpose,
            session_id=session_id,
            user_id=user_id,
        )

    def decrypt_components(
        self,
        encrypted: EncryptedComponents,
        *,
        purpose: str,
        session_id: UUID,
        user_id: UUID,
    ) -> bytes:
        try:
            _validate_version(encrypted.key_version)
            if (
                not isinstance(encrypted.nonce, bytes)
                or len(encrypted.nonce) != _AES_NONCE_BYTES
                or not isinstance(encrypted.ciphertext, bytes)
                or len(encrypted.ciphertext) < _AES_TAG_BYTES
            ):
                raise ValueError
        except (AttributeError, ValueError):
            raise InvalidEncryptedPayload("Encrypted payload is malformed.") from None

        key = self._key_provider.get_key(
            KeyPurpose.SESSION_ENCRYPTION,
            encrypted.key_version,
        )
        _validate_key(key, KeyPurpose.SESSION_ENCRYPTION)
        aad = _associated_data(purpose, session_id, user_id, encrypted.key_version)
        try:
            return AESGCM(key).decrypt(encrypted.nonce, encrypted.ciphertext, aad)
        except (InvalidTag, ValueError):
            raise InvalidEncryptedPayload(
                "Encrypted payload authentication failed."
            ) from None


class HMACSHA256Signer:
    def __init__(self, key_provider: KeyProvider, active_key_version: str) -> None:
        _validate_version(active_key_version)
        self._key_provider = key_provider
        self._active_key_version = active_key_version

    def sign(self, message: bytes) -> str:
        version = self._active_key_version
        key = self._key_provider.get_key(KeyPurpose.CSRF_SIGNING, version)
        _validate_key(key, KeyPurpose.CSRF_SIGNING)
        signature = hmac.new(
            key,
            self._signature_input(version, message),
            hashlib.sha256,
        ).digest()
        return ".".join(
            (
                _CSRF_PAYLOAD_PREFIX,
                version,
                _encode(message),
                _encode(signature),
            )
        )

    def verify(self, token: str) -> bytes:
        try:
            prefix, version, encoded_message, encoded_signature = token.split(".")
            if prefix != _CSRF_PAYLOAD_PREFIX:
                raise ValueError
            _validate_version(version)
            message = _decode(encoded_message)
            signature = _decode(encoded_signature)
            if len(signature) != hashlib.sha256().digest_size:
                raise ValueError
        except (AttributeError, ValueError):
            raise InvalidSignedMessage("Signed message is malformed.") from None

        key = self._key_provider.get_key(KeyPurpose.CSRF_SIGNING, version)
        _validate_key(key, KeyPurpose.CSRF_SIGNING)
        expected = hmac.new(
            key,
            self._signature_input(version, message),
            hashlib.sha256,
        ).digest()
        if not hmac.compare_digest(signature, expected):
            raise InvalidSignedMessage("Signed message authentication failed.")
        return message

    @staticmethod
    def _signature_input(version: str, message: bytes) -> bytes:
        return b"Studywell CSRF signing v1\x00" + version.encode("ascii") + b"\x00" + message
