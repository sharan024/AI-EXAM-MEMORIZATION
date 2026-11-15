import sys
from pathlib import Path

import pytest

from app.core import key_provider
from app.core.config import _PROJECT_ROOT, _read_crypto_settings
from app.core.key_provider import (
    KeyAlreadyExistsError,
    KeyNotFoundError,
    KeyPurpose,
    KeyProviderError,
    KeyStoreCorruptError,
    WindowsDPAPICurrentUserProvider,
    create_key_provider,
)

pytestmark = pytest.mark.skipif(
    sys.platform != "win32",
    reason="DPAPI CurrentUser tests require Windows.",
)


def test_dpapi_key_creation_persists_across_provider_instances(
    tmp_path: Path,
) -> None:
    first = WindowsDPAPICurrentUserProvider(tmp_path)
    first.create_key(KeyPurpose.SESSION_ENCRYPTION, "test-v1")
    original = first.get_key(KeyPurpose.SESSION_ENCRYPTION, "test-v1")
    second = WindowsDPAPICurrentUserProvider(tmp_path)

    assert len(original) == 32
    assert second.get_key(KeyPurpose.SESSION_ENCRYPTION, "test-v1") == original
    assert second.list_versions(KeyPurpose.SESSION_ENCRYPTION) == frozenset({"test-v1"})


def test_dpapi_key_material_is_not_persisted_as_plaintext(tmp_path: Path) -> None:
    provider = WindowsDPAPICurrentUserProvider(tmp_path)
    provider.create_key(KeyPurpose.CSRF_SIGNING, "test-v1")
    key = provider.get_key(KeyPurpose.CSRF_SIGNING, "test-v1")
    stored = (tmp_path / "csrf-signing-test-v1.dpapi").read_bytes()

    assert stored.startswith(b"SWK1")
    assert key not in stored


def test_missing_key_fails_without_generating_a_replacement(tmp_path: Path) -> None:
    provider = WindowsDPAPICurrentUserProvider(tmp_path)

    with pytest.raises(KeyNotFoundError):
        provider.get_key(KeyPurpose.SESSION_ENCRYPTION, "missing-v1")

    assert list(tmp_path.iterdir()) == []


def test_corrupt_key_fails_closed_without_replacement(tmp_path: Path) -> None:
    provider = WindowsDPAPICurrentUserProvider(tmp_path)
    provider.create_key(KeyPurpose.SESSION_ENCRYPTION, "test-v1")
    path = tmp_path / "session-encryption-test-v1.dpapi"
    path.write_bytes(b"corrupted")

    with pytest.raises(KeyStoreCorruptError):
        provider.get_key(KeyPurpose.SESSION_ENCRYPTION, "test-v1")
    assert path.read_bytes() == b"corrupted"


def test_existing_key_is_never_overwritten(tmp_path: Path) -> None:
    provider = WindowsDPAPICurrentUserProvider(tmp_path)
    provider.create_key(KeyPurpose.SESSION_ENCRYPTION, "test-v1")
    key = provider.get_key(KeyPurpose.SESSION_ENCRYPTION, "test-v1")

    with pytest.raises(KeyAlreadyExistsError):
        provider.create_key(KeyPurpose.SESSION_ENCRYPTION, "test-v1")

    assert provider.get_key(KeyPurpose.SESSION_ENCRYPTION, "test-v1") == key


def test_permission_error_is_reported_without_plaintext_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider = WindowsDPAPICurrentUserProvider(tmp_path)

    def fail_protect(*args: object, **kwargs: object) -> bytes:
        _ = args, kwargs
        raise PermissionError("protected operation unavailable")

    monkeypatch.setattr(key_provider, "_dpapi_transform", fail_protect)
    with pytest.raises(PermissionError):
        provider.create_key(KeyPurpose.SESSION_ENCRYPTION, "test-v1")
    assert list(tmp_path.iterdir()) == []


def test_key_file_permission_error_is_reported(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider = WindowsDPAPICurrentUserProvider(tmp_path)
    provider.create_key(KeyPurpose.SESSION_ENCRYPTION, "test-v1")
    original_read_bytes = Path.read_bytes

    def deny_key_read(path: Path) -> bytes:
        if path.name == "session-encryption-test-v1.dpapi":
            raise PermissionError("simulated protected-file access denial")
        return original_read_bytes(path)

    monkeypatch.setattr(Path, "read_bytes", deny_key_read)

    with pytest.raises(PermissionError):
        provider.get_key(KeyPurpose.SESSION_ENCRYPTION, "test-v1")


def test_atomic_write_failure_leaves_no_temporary_or_key_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider = WindowsDPAPICurrentUserProvider(tmp_path)

    def fail_move(source: Path, destination: Path) -> None:
        _ = source, destination
        raise OSError("simulated atomic move failure")

    monkeypatch.setattr(provider, "_move_file_without_replacement", fail_move)
    with pytest.raises(OSError):
        provider.create_key(KeyPurpose.SESSION_ENCRYPTION, "test-v1")

    assert list(tmp_path.iterdir()) == []


def test_provider_rejects_storage_inside_project_tree() -> None:
    storage_path = _PROJECT_ROOT / "backend" / "data" / "test-keys"

    with pytest.raises(KeyProviderError, match="outside the project"):
        WindowsDPAPICurrentUserProvider(storage_path)


def test_configuration_defaults_to_dpapi_and_has_no_raw_key_fields() -> None:
    configuration = _read_crypto_settings(
        {
            "APP_ENV": "development",
            "LOCALAPPDATA": str(Path.home() / "AppData" / "Local"),
        }
    )

    assert configuration.key_provider == "windows_dpapi_current_user"
    assert configuration.key_store_dir == (
        Path.home() / "AppData" / "Local" / "Studywell" / "keys"
    ).resolve()
    assert not hasattr(configuration, "encryption_key")
    assert not hasattr(configuration, "csrf_signing_key")


def test_production_configuration_requires_managed_provider_reference() -> None:
    with pytest.raises(ValueError, match="CRYPTO_KMS_KEY_URI"):
        _read_crypto_settings({"APP_ENV": "production"})

    with pytest.raises(ValueError, match="CRYPTO_KMS_KEY_URI"):
        _read_crypto_settings(
            {
                "APP_ENV": "production",
                "CRYPTO_KEY_PROVIDER": "managed_kms",
            }
        )


def test_production_cannot_select_local_provider() -> None:
    with pytest.raises(ValueError, match="managed_kms"):
        _read_crypto_settings(
            {
                "APP_ENV": "production",
                "CRYPTO_KEY_PROVIDER": "windows_dpapi_current_user",
                "CRYPTO_KMS_KEY_URI": "kms://key-reference",
            }
        )


def test_production_refuses_unsupported_managed_provider() -> None:
    configuration = _read_crypto_settings(
        {
            "APP_ENV": "production",
            "CRYPTO_KEY_PROVIDER": "managed_kms",
            "CRYPTO_KMS_KEY_URI": "kms://key-reference",
        }
    )

    with pytest.raises(KeyProviderError, match="integration is not implemented"):
        create_key_provider(configuration)


def test_raw_key_environment_variables_are_not_read(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SESSION_ENCRYPTION_KEY", "do-not-load-this")
    monkeypatch.setenv("CSRF_SIGNING_KEY", "do-not-load-this-either")
    configuration = _read_crypto_settings({"APP_ENV": "development"})

    assert "do-not-load-this" not in repr(configuration)


@pytest.mark.parametrize("version", ["../outside", "with.dot", "", "a" * 33])
def test_key_version_cannot_escape_storage_namespace(
    tmp_path: Path,
    version: str,
) -> None:
    provider = WindowsDPAPICurrentUserProvider(tmp_path)

    with pytest.raises(ValueError, match="invalid format"):
        provider.get_key(KeyPurpose.SESSION_ENCRYPTION, version)
