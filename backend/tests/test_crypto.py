import base64
import hmac
from uuid import uuid4

import pytest

from app.core.crypto import (
    AES256GCMService,
    HMACSHA256Signer,
    InvalidEncryptedPayload,
    InvalidSignedMessage,
)
from app.core.key_provider import (
    KeyMaterialError,
    KeyNotFoundError,
    KeyPurpose,
)


class MemoryKeyProvider:
    def __init__(self) -> None:
        self.keys: dict[tuple[KeyPurpose, str], bytes] = {}

    def create_key(self, purpose: KeyPurpose, version: str) -> None:
        if (purpose, version) in self.keys:
            raise ValueError("Key already exists.")
        self.keys[(purpose, version)] = bytes([len(self.keys) + 1]) * 32

    def get_key(self, purpose: KeyPurpose, version: str) -> bytes:
        try:
            return self.keys[(purpose, version)]
        except KeyError:
            raise KeyNotFoundError("Test key not found.") from None

    def list_versions(self, purpose: KeyPurpose) -> frozenset[str]:
        return frozenset(
            version
            for key_purpose, version in self.keys
            if key_purpose == purpose
        )


@pytest.fixture
def crypto_services() -> tuple[MemoryKeyProvider, AES256GCMService, HMACSHA256Signer]:
    provider = MemoryKeyProvider()
    provider.create_key(KeyPurpose.SESSION_ENCRYPTION, "enc-v1")
    provider.create_key(KeyPurpose.SESSION_ENCRYPTION, "enc-v2")
    provider.create_key(KeyPurpose.CSRF_SIGNING, "csrf-v1")
    provider.create_key(KeyPurpose.CSRF_SIGNING, "csrf-v2")
    return (
        provider,
        AES256GCMService(provider, "enc-v1"),
        HMACSHA256Signer(provider, "csrf-v1"),
    )


def test_aes_gcm_encrypts_and_decrypts_with_context(
    crypto_services: tuple[MemoryKeyProvider, AES256GCMService, HMACSHA256Signer],
) -> None:
    _, service, _ = crypto_services
    session_id, user_id = uuid4(), uuid4()
    encrypted = service.encrypt(
        b"refresh token",
        purpose="supabase-refresh-token",
        session_id=session_id,
        user_id=user_id,
    )

    assert encrypted.startswith("SWAE1.enc-v1.")
    assert service.decrypt(
        encrypted,
        purpose="supabase-refresh-token",
        session_id=session_id,
        user_id=user_id,
    ) == b"refresh token"


def test_repeated_encryption_uses_different_nonces_and_ciphertexts(
    crypto_services: tuple[MemoryKeyProvider, AES256GCMService, HMACSHA256Signer],
) -> None:
    _, service, _ = crypto_services
    context = {"purpose": "refresh", "session_id": uuid4(), "user_id": uuid4()}

    first = service.encrypt(b"same", **context)
    second = service.encrypt(b"same", **context)

    assert first != second
    assert first.split(".")[2] != second.split(".")[2]


@pytest.mark.parametrize(
    ("purpose", "session_id", "user_id"),
    [
        ("other-purpose", "same-session", "same-user"),
        ("refresh", "other-session", "same-user"),
        ("refresh", "same-session", "other-user"),
    ],
)
def test_aad_context_mismatch_is_rejected(
    crypto_services: tuple[MemoryKeyProvider, AES256GCMService, HMACSHA256Signer],
    purpose: str,
    session_id: str,
    user_id: str,
) -> None:
    _, service, _ = crypto_services
    original_session, original_user = uuid4(), uuid4()
    encrypted = service.encrypt(
        b"secret",
        purpose="refresh",
        session_id=original_session,
        user_id=original_user,
    )
    supplied_session = uuid4() if session_id == "other-session" else original_session
    supplied_user = uuid4() if user_id == "other-user" else original_user
    supplied_purpose = purpose

    with pytest.raises(InvalidEncryptedPayload):
        service.decrypt(
            encrypted,
            purpose=supplied_purpose,
            session_id=supplied_session,
            user_id=supplied_user,
        )


def test_modified_ciphertext_nonce_and_tag_are_rejected(
    crypto_services: tuple[MemoryKeyProvider, AES256GCMService, HMACSHA256Signer],
) -> None:
    _, service, _ = crypto_services
    context = {"purpose": "refresh", "session_id": uuid4(), "user_id": uuid4()}
    encrypted = service.encrypt(b"secret", **context)
    prefix, version, nonce, ciphertext = encrypted.split(".")
    decoded_nonce = bytearray(base64.urlsafe_b64decode(nonce + "=="))
    decoded_ciphertext = bytearray(
        base64.urlsafe_b64decode(ciphertext + "=" * (-len(ciphertext) % 4))
    )

    for changed_nonce, changed_ciphertext in (
        (
            bytes(decoded_nonce),
            bytes([decoded_ciphertext[0] ^ 1]) + bytes(decoded_ciphertext[1:]),
        ),
        (
            bytes([decoded_nonce[0] ^ 1]) + bytes(decoded_nonce[1:]),
            bytes(decoded_ciphertext),
        ),
        (
            bytes(decoded_nonce),
            bytes(decoded_ciphertext[:-1]) + bytes([decoded_ciphertext[-1] ^ 1]),
        ),
    ):
        modified = ".".join(
            (
                prefix,
                version,
                base64.urlsafe_b64encode(changed_nonce).rstrip(b"=").decode(),
                base64.urlsafe_b64encode(changed_ciphertext).rstrip(b"=").decode(),
            )
        )
        with pytest.raises(InvalidEncryptedPayload):
            service.decrypt(modified, **context)


@pytest.mark.parametrize(
    "payload",
    [
        "invalid",
        "SWAE1.enc-v1.abc",
        "SWAE1.enc-v1.YQ.Yg",
        "SWAE2.enc-v1.YWJj.ZGVm",
        "SWAE1.unsupported.YWJj.ZGVm",
        "SWAE1.enc-v1.!invalid!." + "A" * 24,
    ],
)
def test_malformed_truncated_and_unsupported_encrypted_payloads_are_rejected(
    crypto_services: tuple[MemoryKeyProvider, AES256GCMService, HMACSHA256Signer],
    payload: str,
) -> None:
    _, service, _ = crypto_services

    with pytest.raises(InvalidEncryptedPayload):
        service.decrypt(
            payload,
            purpose="refresh",
            session_id=uuid4(),
            user_id=uuid4(),
        )


def test_unknown_encryption_key_version_is_rejected(
    crypto_services: tuple[MemoryKeyProvider, AES256GCMService, HMACSHA256Signer],
) -> None:
    provider, service, _ = crypto_services
    session_id, user_id = uuid4(), uuid4()
    encrypted = service.encrypt(
        b"secret",
        purpose="refresh",
        session_id=session_id,
        user_id=user_id,
    )
    provider.keys.pop((KeyPurpose.SESSION_ENCRYPTION, "enc-v1"))

    with pytest.raises(KeyNotFoundError):
        service.decrypt(
            encrypted,
            purpose="refresh",
            session_id=session_id,
            user_id=user_id,
        )


def test_key_rotation_keeps_old_payload_readable(
    crypto_services: tuple[MemoryKeyProvider, AES256GCMService, HMACSHA256Signer],
) -> None:
    provider, old_service, _ = crypto_services
    session_id, user_id = uuid4(), uuid4()
    encrypted = old_service.encrypt(
        b"secret",
        purpose="refresh",
        session_id=session_id,
        user_id=user_id,
    )
    new_service = AES256GCMService(provider, "enc-v2")
    rotated = new_service.encrypt(
        b"secret",
        purpose="refresh",
        session_id=session_id,
        user_id=user_id,
    )

    assert old_service.decrypt(
        encrypted,
        purpose="refresh",
        session_id=session_id,
        user_id=user_id,
    ) == b"secret"
    assert new_service.decrypt(
        encrypted,
        purpose="refresh",
        session_id=session_id,
        user_id=user_id,
    ) == b"secret"
    assert rotated.startswith("SWAE1.enc-v2.")


def test_invalid_key_length_fails_closed(
    crypto_services: tuple[MemoryKeyProvider, AES256GCMService, HMACSHA256Signer],
) -> None:
    provider, service, _ = crypto_services
    provider.keys[(KeyPurpose.SESSION_ENCRYPTION, "enc-v1")] = b"short"

    with pytest.raises(KeyMaterialError):
        service.encrypt(
            b"secret",
            purpose="refresh",
            session_id=uuid4(),
            user_id=uuid4(),
        )


def test_wrong_valid_length_key_is_rejected(
    crypto_services: tuple[MemoryKeyProvider, AES256GCMService, HMACSHA256Signer],
) -> None:
    provider, service, _ = crypto_services
    session_id, user_id = uuid4(), uuid4()
    encrypted = service.encrypt(
        b"secret",
        purpose="refresh",
        session_id=session_id,
        user_id=user_id,
    )
    provider.keys[(KeyPurpose.SESSION_ENCRYPTION, "enc-v1")] = b"x" * 32

    with pytest.raises(InvalidEncryptedPayload):
        service.decrypt(
            encrypted,
            purpose="refresh",
            session_id=session_id,
            user_id=user_id,
        )


def test_hmac_sign_and_verify_and_versioned_rotation(
    crypto_services: tuple[MemoryKeyProvider, AES256GCMService, HMACSHA256Signer],
) -> None:
    provider, _, signer = crypto_services
    token = signer.sign(b"session-bound csrf")
    newer_signer = HMACSHA256Signer(provider, "csrf-v2")

    assert token.startswith("SWCS1.csrf-v1.")
    assert signer.verify(token) == b"session-bound csrf"
    assert newer_signer.verify(token) == b"session-bound csrf"
    assert newer_signer.sign(b"new token").startswith("SWCS1.csrf-v2.")


def test_hmac_rejects_modified_message_and_signature(
    crypto_services: tuple[MemoryKeyProvider, AES256GCMService, HMACSHA256Signer],
) -> None:
    _, _, signer = crypto_services
    token = signer.sign(b"message")
    prefix, version, message, signature = token.split(".")
    tampered_message = _base64(b"changed")
    changed_signature = signature[:-1] + ("A" if signature[-1] != "A" else "B")

    for modified in (
        ".".join((prefix, version, tampered_message, signature)),
        ".".join((prefix, version, message, changed_signature)),
    ):
        with pytest.raises(InvalidSignedMessage):
            signer.verify(modified)


def test_hmac_rejects_malformed_and_unknown_versions(
    crypto_services: tuple[MemoryKeyProvider, AES256GCMService, HMACSHA256Signer],
) -> None:
    _, _, signer = crypto_services
    token = signer.sign(b"message")
    parts = token.split(".")
    unknown_version = ".".join((parts[0], "unknown", *parts[2:]))

    with pytest.raises(InvalidSignedMessage):
        signer.verify("invalid")
    from app.core.key_provider import KeyNotFoundError

    with pytest.raises(KeyNotFoundError):
        signer.verify(unknown_version)


def test_signing_uses_constant_time_comparison(
    crypto_services: tuple[MemoryKeyProvider, AES256GCMService, HMACSHA256Signer],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, _, signer = crypto_services
    token = signer.sign(b"message")
    calls: list[tuple[bytes, bytes]] = []
    original_compare_digest = hmac.compare_digest

    def compare_digest(left: bytes, right: bytes) -> bool:
        calls.append((left, right))
        return original_compare_digest(left, right)

    monkeypatch.setattr(hmac, "compare_digest", compare_digest)

    assert signer.verify(token) == b"message"
    assert len(calls) == 1


def test_encryption_and_csrf_use_separate_keys(
    crypto_services: tuple[MemoryKeyProvider, AES256GCMService, HMACSHA256Signer],
) -> None:
    provider, _, _ = crypto_services

    assert provider.get_key(KeyPurpose.SESSION_ENCRYPTION, "enc-v1") != provider.get_key(
        KeyPurpose.CSRF_SIGNING,
        "csrf-v1",
    )


def _base64(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")
