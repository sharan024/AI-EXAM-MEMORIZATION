import os
import re
import tempfile
import threading
from pathlib import Path

from pydantic import ValidationError

from app.schemas.documents import DocumentRecord, RegionOCRResult

_DOCUMENT_ID_PATTERN = re.compile(r"^[0-9a-f]{32}$")
_DOCUMENT_UPDATE_LOCK = threading.RLock()


class DocumentStoreError(Exception):
    pass


class LocalDocumentStore:
    """Persist extracted document records as JSON files in a local data directory."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def save(self, record: DocumentRecord, source_pdf: bytes) -> None:
        document_id = record.metadata.document_id
        if not _DOCUMENT_ID_PATTERN.fullmatch(document_id):
            raise DocumentStoreError("Invalid document ID.")

        json_target = self.root / f"{document_id}.json"
        pdf_target = self.root / f"{document_id}.pdf"
        temporary_json_path: Path | None = None
        temporary_pdf_path: Path | None = None
        pdf_saved = False
        try:
            self.root.mkdir(parents=True, exist_ok=True)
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
                if pdf_saved and not json_target.exists():
                    pdf_target.unlink(missing_ok=True)
            except OSError as exc:
                raise DocumentStoreError("Temporary document data could not be cleaned up.") from exc

    def _write_temporary_file(self, content: bytes, suffix: str) -> Path:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=self.root,
            prefix=".document-",
            suffix=suffix,
            delete=False,
        ) as temporary_file:
            temporary_path = Path(temporary_file.name)
            temporary_file.write(content)
            temporary_file.flush()
            os.fsync(temporary_file.fileno())
        return temporary_path

    def get(self, document_id: str) -> DocumentRecord | None:
        if not _DOCUMENT_ID_PATTERN.fullmatch(document_id):
            return None

        record_path = self.root / f"{document_id}.json"
        try:
            return DocumentRecord.model_validate_json(record_path.read_bytes())
        except FileNotFoundError:
            return None
        except (OSError, ValidationError, ValueError) as exc:
            raise DocumentStoreError("Stored document data could not be read.") from exc

    def get_source_pdf(self, document_id: str) -> bytes | None:
        if not _DOCUMENT_ID_PATTERN.fullmatch(document_id):
            return None

        try:
            return (self.root / f"{document_id}.pdf").read_bytes()
        except FileNotFoundError:
            return None
        except OSError as exc:
            raise DocumentStoreError("Stored source PDF could not be read.") from exc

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
        json_target = self.root / f"{record.metadata.document_id}.json"
        temporary_json_path: Path | None = None
        try:
            temporary_json_path = self._write_temporary_file(
                record.model_dump_json().encode("utf-8"),
                ".json.tmp",
            )
            os.replace(temporary_json_path, json_target)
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
