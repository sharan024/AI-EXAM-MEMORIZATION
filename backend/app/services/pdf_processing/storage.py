import os
import re
import tempfile
from pathlib import Path

from pydantic import ValidationError

from app.schemas.documents import DocumentRecord

_DOCUMENT_ID_PATTERN = re.compile(r"^[0-9a-f]{32}$")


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
