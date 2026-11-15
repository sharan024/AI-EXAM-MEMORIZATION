import ctypes
import os
import re
import secrets
import stat
import sys
import tempfile
from enum import StrEnum
from pathlib import Path
from typing import Protocol

from ctypes import wintypes

from app.core.config import CryptoSettings, settings

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
_KEY_VERSION_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,32}$")
_KEY_FILE_MAGIC = b"SWK1"
_KEY_SIZE_BYTES = 32


class KeyPurpose(StrEnum):
    SESSION_ENCRYPTION = "session-encryption"
    CSRF_SIGNING = "csrf-signing"


class KeyProviderError(RuntimeError):
    pass


class KeyNotFoundError(KeyProviderError):
    pass


class KeyAlreadyExistsError(KeyProviderError):
    pass


class KeyStoreCorruptError(KeyProviderError):
    pass


class KeyMaterialError(KeyProviderError):
    pass


class KeyProvider(Protocol):
    def create_key(self, purpose: KeyPurpose, version: str) -> None: ...

    def get_key(self, purpose: KeyPurpose, version: str) -> bytes: ...

    def list_versions(self, purpose: KeyPurpose) -> frozenset[str]: ...


class _DataBlob(ctypes.Structure):
    _fields_ = [
        ("cbData", wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_byte)),
    ]


def _as_blob(data: bytes) -> tuple[_DataBlob, ctypes.Array[ctypes.c_char]]:
    buffer = ctypes.create_string_buffer(data)
    blob = _DataBlob(
        len(data),
        ctypes.cast(buffer, ctypes.POINTER(ctypes.c_byte)),
    )
    return blob, buffer


def _dpapi_transform(data: bytes, entropy: bytes, *, protect: bool) -> bytes:
    if sys.platform != "win32":
        raise KeyProviderError("Windows DPAPI is available only on Windows.")

    input_blob, input_buffer = _as_blob(data)
    entropy_blob, entropy_buffer = _as_blob(entropy)
    output_blob = _DataBlob()
    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    if protect:
        function = crypt32.CryptProtectData
        function.argtypes = [
            ctypes.POINTER(_DataBlob),
            wintypes.LPCWSTR,
            ctypes.POINTER(_DataBlob),
            wintypes.LPVOID,
            wintypes.LPVOID,
            wintypes.DWORD,
            ctypes.POINTER(_DataBlob),
        ]
        function.restype = wintypes.BOOL
        succeeded = function(
            ctypes.byref(input_blob),
            "Studywell protected key",
            ctypes.byref(entropy_blob),
            None,
            None,
            0x1,
            ctypes.byref(output_blob),
        )
    else:
        function = crypt32.CryptUnprotectData
        function.argtypes = [
            ctypes.POINTER(_DataBlob),
            ctypes.POINTER(wintypes.LPWSTR),
            ctypes.POINTER(_DataBlob),
            wintypes.LPVOID,
            wintypes.LPVOID,
            wintypes.DWORD,
            ctypes.POINTER(_DataBlob),
        ]
        function.restype = wintypes.BOOL
        succeeded = function(
            ctypes.byref(input_blob),
            None,
            ctypes.byref(entropy_blob),
            None,
            None,
            0x1,
            ctypes.byref(output_blob),
        )

    _ = input_buffer, entropy_buffer
    if not succeeded:
        raise KeyStoreCorruptError(
            "DPAPI could not protect or unprotect the key material."
        )

    try:
        return ctypes.string_at(output_blob.pbData, output_blob.cbData)
    finally:
        kernel32.LocalFree.argtypes = [wintypes.HLOCAL]
        kernel32.LocalFree.restype = wintypes.HLOCAL
        kernel32.LocalFree(ctypes.cast(output_blob.pbData, wintypes.HLOCAL))


class WindowsDPAPICurrentUserProvider:
    def __init__(self, storage_dir: Path) -> None:
        self._storage_dir = storage_dir.expanduser().resolve()
        try:
            self._storage_dir.relative_to(_PROJECT_ROOT)
        except ValueError:
            pass
        else:
            raise KeyProviderError(
                "Protected key storage must be outside the project directory."
            )
        if sys.platform != "win32":
            raise KeyProviderError("Windows DPAPI is available only on Windows.")

    @staticmethod
    def _validate_version(version: str) -> None:
        if not _KEY_VERSION_PATTERN.fullmatch(version):
            raise ValueError("Key version has an invalid format.")

    @staticmethod
    def _validate_purpose(purpose: KeyPurpose) -> None:
        if not isinstance(purpose, KeyPurpose):
            raise ValueError("Key purpose is not supported.")

    def _key_path(self, purpose: KeyPurpose, version: str) -> Path:
        self._validate_purpose(purpose)
        self._validate_version(version)
        return self._storage_dir / f"{purpose.value}-{version}.dpapi"

    @staticmethod
    def _entropy(purpose: KeyPurpose, version: str) -> bytes:
        return f"Studywell key provider v1:{purpose.value}:{version}".encode("ascii")

    def create_key(self, purpose: KeyPurpose, version: str) -> None:
        path = self._key_path(purpose, version)
        key_material = secrets.token_bytes(_KEY_SIZE_BYTES)
        protected = _KEY_FILE_MAGIC + _dpapi_transform(
            key_material,
            self._entropy(purpose, version),
            protect=True,
        )
        self._storage_dir.mkdir(parents=True, exist_ok=True)
        try:
            self._atomic_create(path, protected)
        except FileExistsError:
            raise KeyAlreadyExistsError(
                f"A key already exists for {purpose.value} version {version}."
            ) from None

    def get_key(self, purpose: KeyPurpose, version: str) -> bytes:
        path = self._key_path(purpose, version)
        try:
            file_info = path.lstat()
            if stat.S_ISLNK(file_info.st_mode) or not stat.S_ISREG(file_info.st_mode):
                raise KeyStoreCorruptError("Protected key file is not a regular file.")
            protected = path.read_bytes()
        except FileNotFoundError:
            raise KeyNotFoundError(
                f"No key exists for {purpose.value} version {version}."
            ) from None

        if not protected.startswith(_KEY_FILE_MAGIC):
            raise KeyStoreCorruptError("Protected key file has an invalid format.")
        try:
            key_material = _dpapi_transform(
                protected[len(_KEY_FILE_MAGIC) :],
                self._entropy(purpose, version),
                protect=False,
            )
        except KeyStoreCorruptError:
            raise KeyStoreCorruptError(
                "Protected key material is corrupted or unavailable."
            ) from None
        if len(key_material) != _KEY_SIZE_BYTES:
            raise KeyStoreCorruptError("Protected key material has an invalid length.")
        return key_material

    def list_versions(self, purpose: KeyPurpose) -> frozenset[str]:
        self._validate_purpose(purpose)
        if not self._storage_dir.exists():
            return frozenset()
        prefix = f"{purpose.value}-"
        versions: set[str] = set()
        for path in self._storage_dir.glob(f"{prefix}*.dpapi"):
            version = path.name[len(prefix) : -len(".dpapi")]
            if _KEY_VERSION_PATTERN.fullmatch(version):
                versions.add(version)
        return frozenset(versions)

    def _atomic_create(self, path: Path, contents: bytes) -> None:
        descriptor, temporary_name = tempfile.mkstemp(
            prefix=".key-",
            suffix=".tmp",
            dir=self._storage_dir,
        )
        temporary_path = Path(temporary_name)
        try:
            with os.fdopen(descriptor, "wb") as file:
                file.write(contents)
                file.flush()
                os.fsync(file.fileno())
            self._move_file_without_replacement(temporary_path, path)
        finally:
            try:
                temporary_path.unlink()
            except FileNotFoundError:
                pass

    @staticmethod
    def _move_file_without_replacement(source: Path, destination: Path) -> None:
        if sys.platform != "win32":
            raise KeyProviderError("Atomic DPAPI key storage requires Windows.")
        move_file = ctypes.WinDLL("kernel32", use_last_error=True).MoveFileExW
        move_file.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD]
        move_file.restype = wintypes.BOOL
        if not move_file(str(source), str(destination), 0x8):
            error = ctypes.get_last_error()
            if error in {80, 183}:
                raise FileExistsError(error, "Key file already exists.", str(destination))
            raise ctypes.WinError(error)


def create_key_provider(
    crypto_settings: CryptoSettings | None = None,
) -> KeyProvider:
    configuration = crypto_settings or settings.crypto
    if configuration.app_environment == "production":
        if configuration.key_provider != "managed_kms":
            raise KeyProviderError(
                "Production cryptography requires a managed KMS provider."
            )
        if not configuration.managed_key_provider_uri:
            raise KeyProviderError(
                "Production cryptography requires a managed key provider reference."
            )
        raise KeyProviderError(
            "Managed KMS integration is not implemented; refusing to use a local provider."
        )

    if configuration.key_provider != "windows_dpapi_current_user":
        raise KeyProviderError("The configured key provider is not supported.")
    if configuration.key_store_dir is None:
        raise KeyProviderError("Local protected key storage is not configured.")
    return WindowsDPAPICurrentUserProvider(configuration.key_store_dir)
