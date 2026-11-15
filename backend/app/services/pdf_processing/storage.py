import os
import re
import tempfile
import threading
from pathlib import Path

from pydantic import ValidationError

from app.core.config import validate_document_storage_dir
from app.schemas.documents import DocumentRecord, RegionOCRResult

_DOCUMENT_ID_PATTERN = re.compile(r"^[0-9a-f]{32}$")
_DOCUMENT_UPDATE_LOCK = threading.RLock()
_STORAGE_SUFFIXES = {".json", ".pdf"}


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
                json_target = self._storage_path(document_id, ".json")
                pdf_target = self._storage_path(document_id, ".pdf")
                if json_target.exists() or pdf_target.exists():
                    raise DocumentStoreError("Document ID already exists.")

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
            raise DocumentStoreError("Stored source PDF does not match document metadata.")
        return content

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
