from app.core.config import settings
from app.core.key_provider import KeyNotFoundError, KeyPurpose, create_key_provider


def main() -> None:
    provider = create_key_provider()
    configured_keys = (
        (KeyPurpose.SESSION_ENCRYPTION, settings.crypto.active_encryption_key_version),
        (KeyPurpose.CSRF_SIGNING, settings.crypto.active_csrf_key_version),
    )
    for purpose, version in configured_keys:
        try:
            provider.get_key(purpose, version)
        except KeyNotFoundError:
            provider.create_key(purpose, version)
    print("Protected encryption and CSRF signing keys are provisioned.")


if __name__ == "__main__":
    main()
