import os
import re
import tempfile
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from pydantic import ValidationError

from app.core.config import validate_document_storage_dir
from app.schemas.documents import DocumentRecord, RegionOCRResult

_DOCUMENT_ID_PATTERN = re.compile(r"^[0-9a-f]{32}$")
_TEMPORARY_FILE_PATTERN = re.compile(
    r"^\.document-[A-Za-z0-9_-]+\.(?:pdf|json)\.tmp$"
)
_DELETION_MARKER_PATTERN = re.compile(r"^\.document-([0-9a-f]{32})\.deleting$")
_DOCUMENT_UPDATE_LOCK = threading.RLock()
_STORAGE_SUFFIXES = {".json", ".pdf"}


@dataclass(frozen=True)
class StorageFinding:
    code: str
    entry_name: str
    document_id: str | None = None
    modified_at: datetime | None = None


class DocumentStoreError(Exception):
    pass


class LocalDocumentStore:
    """Persist extracted document records as JSON files in a local data directory."""

    def __init__(self, root: Path | str) -> None:
        try:
            self.root = validate_document_storage_dir(root)
        except (OSError, RuntimeError, ValueError) as exc:
            raise DocumentStoreError("Document storage location is invalid.") from exc

    def save(self, record: DocumentRecord, source_pdf: bytes) -> None:
        document_id = record.metadata.document_id
        self._validate_record(record, document_id)
        if record.metadata.file_size_bytes != len(source_pdf):
            raise DocumentStoreError("Document metadata is invalid.")

        temporary_json_path: Path | None = None
        temporary_pdf_path: Path | None = None
        json_target: Path | None = None
        pdf_target: Path | None = None
        pdf_saved = False
        with _DOCUMENT_UPDATE_LOCK:
            try:
                self._ensure_root()
                if self._has_deletion_marker(document_id) or self._associated_paths(
                    document_id
                ):
                    raise DocumentStoreError("Document ID already exists.")
                json_target = self._storage_path(document_id, ".json")
                pdf_target = self._storage_path(document_id, ".pdf")

                temporary_pdf_path = self._write_temporary_file(source_pdf, ".pdf.tmp")
                temporary_json_path = self._write_temporary_file(
                    record.model_dump_json().encode("utf-8"),
                    ".json.tmp",
                )
                os.replace(temporary_pdf_path, pdf_target)
                pdf_saved = True
                os.replace(temporary_json_path, json_target)
            except DocumentStoreError:
                raise
            except OSError as exc:
                raise DocumentStoreError("Document storage failed.") from exc
            finally:
                try:
                    for temporary_path in (temporary_json_path, temporary_pdf_path):
                        if temporary_path is not None:
                            temporary_path.unlink(missing_ok=True)
                    if (
                        pdf_saved
                        and json_target is not None
                        and pdf_target is not None
                        and not json_target.exists()
                    ):
                        pdf_target.unlink(missing_ok=True)
                except OSError as exc:
                    raise DocumentStoreError(
                        "Temporary document data could not be cleaned up."
                    ) from exc

    def _ensure_root(self) -> None:
        try:
            self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
            resolved_root = self.root.resolve()
        except (OSError, RuntimeError) as exc:
            raise DocumentStoreError("Document storage location is invalid.") from exc
        if resolved_root != self.root:
            raise DocumentStoreError("Document storage location is invalid.")
        if os.name != "nt":
            self.root.chmod(0o700)

    def _storage_path(self, document_id: str, suffix: str) -> Path:
        if not _DOCUMENT_ID_PATTERN.fullmatch(document_id):
            raise DocumentStoreError("Invalid document ID.")
        if suffix not in _STORAGE_SUFFIXES:
            raise DocumentStoreError("Invalid document storage path.")

        try:
            root = self.root.resolve()
            if root != self.root:
                raise DocumentStoreError("Document storage location is invalid.")
            path = self.root / f"{document_id}{suffix}"
            if path.is_symlink() or path.resolve(strict=False).parent != root:
                raise DocumentStoreError("Document storage path is invalid.")
        except (OSError, RuntimeError) as exc:
            raise DocumentStoreError("Document storage path is invalid.") from exc
        return path

    def _has_deletion_marker(self, document_id: str) -> bool:
        marker = self._deletion_marker_path(document_id)
        if not marker.exists():
            return False
        if not marker.is_file():
            raise DocumentStoreError("Invalid document deletion marker.")
        return True

    def _deletion_marker_path(self, document_id: str) -> Path:
        if not _DOCUMENT_ID_PATTERN.fullmatch(document_id):
            raise DocumentStoreError("Invalid document ID.")
        try:
            root = self.root.resolve()
            if root != self.root:
                raise DocumentStoreError("Document storage location is invalid.")
            path = self.root / f".document-{document_id}.deleting"
            if self._is_link_or_junction(path) or path.resolve(strict=False).parent != root:
                raise DocumentStoreError("Document storage path is invalid.")
        except (OSError, RuntimeError) as exc:
            raise DocumentStoreError("Document storage path is invalid.") from exc
        return path

    @staticmethod
    def _is_link_or_junction(path: Path) -> bool:
        if path.is_symlink():
            return True
        is_junction = getattr(path, "is_junction", None)
        return bool(is_junction and is_junction())

    def _validate_path_in_root(self, path: Path) -> None:
        try:
            if self._is_link_or_junction(path):
                raise DocumentStoreError("Unexpected symlink in document storage.")
            path.resolve(strict=False).relative_to(self.root)
        except ValueError as exc:
            raise DocumentStoreError("Document storage path is invalid.") from exc
        except (OSError, RuntimeError) as exc:
            raise DocumentStoreError("Document storage path is invalid.") from exc

    def _associated_paths(self, document_id: str) -> list[Path]:
        if not self.root.exists():
            return []
        try:
            paths = [
                entry
                for entry in self.root.iterdir()
                if entry.name == document_id or entry.name.startswith(f"{document_id}.")
            ]
        except OSError as exc:
            raise DocumentStoreError("Document storage could not be inspected.") from exc
        for path in paths:
            self._validate_path_in_root(path)
        return paths

    def _validate_path_tree(self, path: Path) -> None:
        self._validate_path_in_root(path)
        if not path.exists():
            return
        if path.is_dir():
            try:
                children = list(path.iterdir())
            except OSError as exc:
                raise DocumentStoreError("Document assets could not be inspected.") from exc
            for child in children:
                self._validate_path_tree(child)
        elif not path.is_file():
            raise DocumentStoreError("Unexpected entry in document storage.")

    def _remove_path(self, path: Path) -> int:
        self._validate_path_in_root(path)
        try:
            if not path.exists():
                return 0
            if path.is_dir():
                removed_files = 0
                for child in list(path.iterdir()):
                    removed_files += self._remove_path(child)
                path.rmdir()
                return removed_files
            path.unlink()
            return 1
        except FileNotFoundError:
            return 0
        except OSError as exc:
            raise DocumentStoreError("Document data could not be removed.") from exc

    def delete(self, document_id: str) -> int | None:
        if not _DOCUMENT_ID_PATTERN.fullmatch(document_id):
            return None

        with _DOCUMENT_UPDATE_LOCK:
            marker = self._deletion_marker_path(document_id)
            already_tombstoned = self._has_deletion_marker(document_id)
            if not already_tombstoned and self.get(document_id) is None:
                return None

            if not already_tombstoned:
                try:
                    descriptor = os.open(
                        marker,
                        os.O_CREAT | os.O_EXCL | os.O_WRONLY,
                        0o600,
                    )
                    os.close(descriptor)
                except FileExistsError:
                    if not self._has_deletion_marker(document_id):
                        raise DocumentStoreError("Document deletion could not be started.")
                except OSError as exc:
                    raise DocumentStoreError("Document deletion could not be started.") from exc

            try:
                paths = self._associated_paths(document_id)
                for path in paths:
                    self._validate_path_tree(path)
                removed_files = sum(self._remove_path(path) for path in paths)
                marker.unlink(missing_ok=True)
                return removed_files
            except DocumentStoreError:
                raise
            except OSError as exc:
                raise DocumentStoreError("Document deletion could not be completed.") from exc

    def document_ids(self) -> list[str]:
        if not self.root.exists():
            return []
        try:
            return sorted(
                entry.stem
                for entry in self.root.iterdir()
                if entry.suffix == ".json"
                and _DOCUMENT_ID_PATTERN.fullmatch(entry.stem)
            )
        except OSError as exc:
            raise DocumentStoreError("Document storage could not be inspected.") from exc

    def pending_deletion_ids(self) -> list[str]:
        if not self.root.exists():
            return []
        try:
            ids: list[str] = []
            for entry in self.root.iterdir():
                match = _DELETION_MARKER_PATTERN.fullmatch(entry.name)
                if match is None:
                    continue
                marker = self._deletion_marker_path(match.group(1))
                if self._is_link_or_junction(marker):
                    raise DocumentStoreError("Unexpected symlink in document storage.")
                if not marker.is_file():
                    raise DocumentStoreError("Invalid document deletion marker.")
                ids.append(match.group(1))
            return sorted(ids)
        except OSError as exc:
            raise DocumentStoreError("Deletion markers could not be inspected.") from exc

    def inspect_orphans(self) -> list[StorageFinding]:
        if not self.root.exists():
            return []
        groups: dict[str, list[Path]] = {}
        findings: list[StorageFinding] = []
        symlinked_ids: set[str] = set()
        pending_ids: set[str] = set()
        try:
            entries = list(self.root.iterdir())
        except OSError as exc:
            raise DocumentStoreError("Document storage could not be inspected.") from exc

        for entry in entries:
            marker_match = _DELETION_MARKER_PATTERN.fullmatch(entry.name)
            if marker_match:
                if self._is_link_or_junction(entry):
                    findings.append(StorageFinding("unexpected_symlink", entry.name))
                else:
                    pending_ids.add(marker_match.group(1))
                    findings.append(
                        StorageFinding(
                            "pending_deletion",
                            entry.name,
                            marker_match.group(1),
                        )
                    )
                continue
            if _TEMPORARY_FILE_PATTERN.fullmatch(entry.name):
                try:
                    if self._is_link_or_junction(entry):
                        findings.append(StorageFinding("unexpected_symlink", entry.name))
                    elif not entry.is_file():
                        findings.append(StorageFinding("unexpected_temp_entry", entry.name))
                    else:
                        modified = datetime.fromtimestamp(
                            entry.stat(follow_symlinks=False).st_mtime,
                            timezone.utc,
                        )
                        findings.append(
                            StorageFinding(
                                "temporary_file",
                                entry.name,
                                modified_at=modified,
                            )
                        )
                except OSError as exc:
                    raise DocumentStoreError(
                        "Temporary storage entries could not be inspected."
                    ) from exc
                continue

            document_id = entry.name.split(".", maxsplit=1)[0]
            if self._is_link_or_junction(entry):
                findings.append(StorageFinding("unexpected_symlink", entry.name))
                if _DOCUMENT_ID_PATTERN.fullmatch(document_id):
                    symlinked_ids.add(document_id)
                continue
            if _DOCUMENT_ID_PATTERN.fullmatch(document_id):
                groups.setdefault(document_id, []).append(entry)
            else:
                findings.append(StorageFinding("unreferenced_entry", entry.name))

        for document_id, paths in groups.items():
            if document_id in pending_ids:
                continue
            names = {path.name for path in paths}
            if document_id in symlinked_ids:
                continue
            if f"{document_id}.json" not in names:
                findings.append(
                    StorageFinding("missing_metadata", f"{document_id}.json", document_id)
                )
                continue
            try:
                record = self.get(document_id)
            except DocumentStoreError:
                findings.append(
                    StorageFinding("invalid_metadata", f"{document_id}.json", document_id)
                )
                continue
            if record is None:
                findings.append(
                    StorageFinding("missing_metadata", f"{document_id}.json", document_id)
                )
            elif f"{document_id}.pdf" not in names:
                findings.append(
                    StorageFinding("missing_original_pdf", f"{document_id}.pdf", document_id)
                )
            elif not self.has_valid_source_pdf(document_id):
                findings.append(
                    StorageFinding("invalid_original_pdf", f"{document_id}.pdf", document_id)
                )
            elif record.metadata.uploaded_at.tzinfo is None:
                findings.append(
                    StorageFinding(
                        "invalid_creation_timestamp",
                        f"{document_id}.json",
                        document_id,
                    )
                )
        return findings

    def cleanup_stale_temporary_files(
        self,
        older_than: datetime,
        dry_run: bool,
    ) -> list[str]:
        if not self.root.exists():
            return []
        try:
            entries = list(self.root.iterdir())
        except OSError as exc:
            raise DocumentStoreError("Document storage could not be inspected.") from exc

        removed_or_selected: list[str] = []
        for entry in entries:
            if not _TEMPORARY_FILE_PATTERN.fullmatch(entry.name):
                continue
            if self._is_link_or_junction(entry):
                continue
            self._validate_path_in_root(entry)
            try:
                modified_at = datetime.fromtimestamp(
                    entry.stat(follow_symlinks=False).st_mtime,
                    timezone.utc,
                )
            except OSError as exc:
                raise DocumentStoreError(
                    "Temporary storage entries could not be inspected."
                ) from exc
            if not entry.is_file():
                continue
            if modified_at >= older_than:
                continue
            if not dry_run:
                self._remove_path(entry)
            removed_or_selected.append(entry.name)
        return removed_or_selected

    def _write_temporary_file(self, content: bytes, suffix: str) -> Path:
        temporary_path: Path | None = None
        completed = False
        try:
            with tempfile.NamedTemporaryFile(
                mode="wb",
                dir=self.root,
                prefix=".document-",
                suffix=suffix,
                delete=False,
            ) as temporary_file:
                temporary_path = Path(temporary_file.name)
                if os.name != "nt":
                    os.chmod(temporary_path, 0o600)
                temporary_file.write(content)
                temporary_file.flush()
                os.fsync(temporary_file.fileno())
            if temporary_path.resolve(strict=False).parent != self.root:
                raise DocumentStoreError("Temporary document path is invalid.")
            completed = True
            return temporary_path
        except (OSError, RuntimeError) as exc:
            raise DocumentStoreError("Document storage failed.") from exc
        finally:
            if not completed and temporary_path is not None:
                try:
                    temporary_path.unlink(missing_ok=True)
                except OSError as exc:
                    raise DocumentStoreError(
                        "Temporary document data could not be cleaned up."
                    ) from exc

    def _validate_record(self, record: DocumentRecord, document_id: str) -> None:
        if (
            not _DOCUMENT_ID_PATTERN.fullmatch(document_id)
            or record.metadata.document_id != document_id
            or record.outline.document_id != document_id
            or record.metadata.file_size_bytes < 1
            or record.metadata.total_pages != len(record.pages)
            or record.metadata.total_pages < 1
            or record.metadata.page_summary.total_pages != len(record.pages)
            or any(page.page_number != index for index, page in enumerate(record.pages, 1))
            or any(
                heading.page_number < 1
                or heading.page_number > len(record.pages)
                for heading in record.outline.headings
            )
        ):
            raise DocumentStoreError("Document metadata is invalid.")

    def get(self, document_id: str) -> DocumentRecord | None:
        if not _DOCUMENT_ID_PATTERN.fullmatch(document_id):
            return None

        with _DOCUMENT_UPDATE_LOCK:
            if self._has_deletion_marker(document_id):
                return None
            record_path = self._storage_path(document_id, ".json")
            try:
                record = DocumentRecord.model_validate_json(record_path.read_bytes())
                self._validate_record(record, document_id)
                return record
            except FileNotFoundError:
                return None
            except DocumentStoreError:
                raise
            except (OSError, ValidationError, ValueError) as exc:
                raise DocumentStoreError("Stored document data could not be read.") from exc

    def get_source_pdf(self, document_id: str) -> bytes | None:
        if not _DOCUMENT_ID_PATTERN.fullmatch(document_id):
            return None
        with _DOCUMENT_UPDATE_LOCK:
            record = self.get(document_id)
            if record is None:
                return None

            source_path = self._storage_path(document_id, ".pdf")
            try:
                content = source_path.read_bytes()
            except FileNotFoundError:
                return None
            except (OSError, RuntimeError) as exc:
                raise DocumentStoreError("Stored source PDF could not be read.") from exc
            if len(content) != record.metadata.file_size_bytes:
                raise DocumentStoreError(
                    "Stored source PDF does not match document metadata."
                )
            return content

    def has_valid_source_pdf(self, document_id: str) -> bool:
        if not _DOCUMENT_ID_PATTERN.fullmatch(document_id):
            return False
        with _DOCUMENT_UPDATE_LOCK:
            record = self.get(document_id)
            if record is None:
                return False
            source_path = self._storage_path(document_id, ".pdf")
            try:
                return (
                    source_path.is_file()
                    and source_path.stat().st_size == record.metadata.file_size_bytes
                )
            except FileNotFoundError:
                return False
            except OSError as exc:
                raise DocumentStoreError("Stored source PDF could not be inspected.") from exc

    def append_region_ocr_result(
        self,
        document_id: str,
        page_number: int,
        result: RegionOCRResult,
    ) -> DocumentRecord | None:
        if not _DOCUMENT_ID_PATTERN.fullmatch(document_id):
            return None

        with _DOCUMENT_UPDATE_LOCK:
            record = self.get(document_id)
            if record is None:
                return None
            if page_number < 1 or page_number > len(record.pages):
                raise DocumentStoreError("The selected document page is invalid.")

            page_index = page_number - 1
            updated_page = record.pages[page_index].model_copy(
                update={
                    "region_ocr_results": [
                        *record.pages[page_index].region_ocr_results,
                        result,
                    ]
                }
            )
            pages = list(record.pages)
            pages[page_index] = updated_page
            updated_record = DocumentRecord.model_validate(
                {
                    **record.model_dump(),
                    "pages": pages,
                }
            )
            self._replace_record(updated_record)
            return updated_record

    def _replace_record(self, record: DocumentRecord) -> None:
        self._validate_record(record, record.metadata.document_id)
        json_target = self._storage_path(record.metadata.document_id, ".json")
        temporary_json_path: Path | None = None
        try:
            temporary_json_path = self._write_temporary_file(
                record.model_dump_json().encode("utf-8"),
                ".json.tmp",
            )
            os.replace(temporary_json_path, json_target)
        except DocumentStoreError:
            raise
        except OSError as exc:
            raise DocumentStoreError("Updated document data could not be stored.") from exc
        finally:
            if temporary_json_path is not None:
                try:
                    temporary_json_path.unlink(missing_ok=True)
                except OSError as exc:
                    raise DocumentStoreError(
                        "Temporary document data could not be cleaned up."
                    ) from exc
