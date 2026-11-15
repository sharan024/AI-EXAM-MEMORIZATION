import argparse
import logging
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from app.core.config import settings
from app.services.pdf_processing.storage import (
    DocumentStoreError,
    LocalDocumentStore,
    StorageFinding,
)

_LOGGER = logging.getLogger("document_lifecycle")


@dataclass(frozen=True)
class CleanupResult:
    expired_candidates: tuple[str, ...]
    deleted_documents: tuple[str, ...]
    stale_temporary_candidates: tuple[str, ...]
    removed_temporary_files: tuple[str, ...]
    pending_deletions: tuple[str, ...]
    resumed_deletions: tuple[str, ...]
    failed_document_ids: tuple[str, ...]
    temporary_cleanup_failed: bool
    findings: tuple[StorageFinding, ...]


def find_expired_document_ids(
    store: LocalDocumentStore,
    retention_days: int,
    now: datetime | None = None,
) -> list[str]:
    if retention_days < 0:
        raise ValueError("Retention days must be non-negative.")
    if retention_days == 0:
        return []

    current_time = now or datetime.now(timezone.utc)
    if current_time.tzinfo is None:
        raise ValueError("The current time must include a timezone.")
    try:
        cutoff = current_time - timedelta(days=retention_days)
    except OverflowError as exc:
        raise ValueError("Retention days are too large.") from exc
    expired: list[str] = []
    for document_id in store.document_ids():
        try:
            record = store.get(document_id)
            if record is None or not store.has_valid_source_pdf(document_id):
                continue
        except DocumentStoreError:
            continue
        uploaded_at = record.metadata.uploaded_at
        if uploaded_at.tzinfo is None:
            continue
        if uploaded_at.astimezone(timezone.utc) <= cutoff:
            expired.append(document_id)
    return expired


def cleanup_storage(
    store: LocalDocumentStore,
    *,
    retention_days: int,
    orphan_grace_hours: int = 24,
    execute: bool = False,
    now: datetime | None = None,
) -> CleanupResult:
    if orphan_grace_hours < 0:
        raise ValueError("Orphan grace hours must be non-negative.")
    current_time = now or datetime.now(timezone.utc)
    if current_time.tzinfo is None:
        raise ValueError("The current time must include a timezone.")
    try:
        temporary_cutoff = current_time - timedelta(hours=orphan_grace_hours)
    except OverflowError as exc:
        raise ValueError("Orphan grace hours are too large.") from exc

    findings = tuple(store.inspect_orphans())
    pending = tuple(store.pending_deletion_ids())
    expired = tuple(find_expired_document_ids(store, retention_days, current_time))
    stale_temporary = tuple(
        store.cleanup_stale_temporary_files(temporary_cutoff, dry_run=True)
    )

    deleted_documents: list[str] = []
    resumed_deletions: list[str] = []
    failed_documents: list[str] = []
    removed_temporary: tuple[str, ...] = ()
    temporary_cleanup_failed = False
    if execute:
        for document_id in pending:
            try:
                store.delete(document_id)
                resumed_deletions.append(document_id)
            except DocumentStoreError:
                failed_documents.append(document_id)
        for document_id in expired:
            try:
                if store.delete(document_id) is not None:
                    deleted_documents.append(document_id)
            except DocumentStoreError:
                failed_documents.append(document_id)
        try:
            removed_temporary = tuple(
                store.cleanup_stale_temporary_files(temporary_cutoff, dry_run=False)
            )
        except DocumentStoreError:
            temporary_cleanup_failed = True
            _LOGGER.error("Temporary-file cleanup failed.")

    return CleanupResult(
        expired_candidates=expired,
        deleted_documents=tuple(deleted_documents),
        stale_temporary_candidates=stale_temporary,
        removed_temporary_files=removed_temporary,
        pending_deletions=pending,
        resumed_deletions=tuple(resumed_deletions),
        failed_document_ids=tuple(failed_documents),
        temporary_cleanup_failed=temporary_cleanup_failed,
        findings=findings,
    )


def _non_negative_integer(value: str) -> int:
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be an integer") from exc
    if number < 0:
        raise argparse.ArgumentTypeError("must be non-negative")
    return number


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Inspect document storage and apply configured retention."
    )
    parser.add_argument(
        "--execute",
        action="store_true",
        help="Apply cleanup. Without this flag, the command only reports candidates.",
    )
    parser.add_argument(
        "--retention-days",
        type=_non_negative_integer,
        default=settings.document_retention_days,
        help="Retention period in days; 0 disables expiration cleanup.",
    )
    parser.add_argument(
        "--orphan-grace-hours",
        type=_non_negative_integer,
        default=24,
        help="Minimum age before generated temporary files may be removed.",
    )
    arguments = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    try:
        result = cleanup_storage(
            LocalDocumentStore(settings.document_storage_dir),
            retention_days=arguments.retention_days,
            orphan_grace_hours=arguments.orphan_grace_hours,
            execute=arguments.execute,
        )
    except (DocumentStoreError, ValueError) as exc:
        _LOGGER.error("Storage lifecycle command could not complete: %s", exc)
        return 1

    for finding in result.findings:
        _LOGGER.info(
            "Storage finding: code=%s entry=%s",
            finding.code,
            finding.entry_name,
        )
    _LOGGER.info(
        "Retention candidates: expired_documents=%d stale_temporary_files=%d "
        "pending_deletions=%d",
        len(result.expired_candidates),
        len(result.stale_temporary_candidates),
        len(result.pending_deletions),
    )
    if arguments.execute:
        _LOGGER.info(
            "Cleanup results: deleted_documents=%d removed_temporary_files=%d "
            "resumed_deletions=%d failed_documents=%d",
            len(result.deleted_documents),
            len(result.removed_temporary_files),
            len(result.resumed_deletions),
            len(result.failed_document_ids),
        )
    else:
        _LOGGER.info("Dry run only. Pass --execute to apply cleanup.")
    return 1 if result.failed_document_ids or result.temporary_cleanup_failed else 0


if __name__ == "__main__":
    sys.exit(main())
