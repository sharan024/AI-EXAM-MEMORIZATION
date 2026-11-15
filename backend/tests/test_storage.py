import json
import os
from pathlib import Path

import pymupdf
import pytest

from app.core.config import validate_document_storage_dir
from app.services.pdf_processing import processor, storage
from app.services.pdf_processing.storage import DocumentStoreError, LocalDocumentStore

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def stored_document(monkeypatch):
    monkeypatch.setattr(processor, "_create_ocr_provider", lambda: None)
    pdf = pymupdf.open()
    pdf.new_page().insert_text((72, 72), "Storage security fixture")
    content = pdf.tobytes()
    pdf.close()
    return content, processor.process_pdf("notes.pdf", content)


def test_storage_directory_must_not_be_public_or_unignored() -> None:
    with pytest.raises(ValueError, match="frontend"):
        validate_document_storage_dir(REPOSITORY_ROOT / "frontend" / "public" / "docs")

    with pytest.raises(ValueError, match="ignored data directory"):
        validate_document_storage_dir(REPOSITORY_ROOT / "document-store")


def test_default_ignored_storage_and_external_storage_are_allowed(tmp_path: Path) -> None:
    default_store = REPOSITORY_ROOT / "backend" / "data" / "documents"

    assert validate_document_storage_dir(default_store).is_relative_to(
        (REPOSITORY_ROOT / "backend" / "data").resolve()
    )
    assert validate_document_storage_dir(tmp_path) == tmp_path.resolve()


def test_document_ids_cannot_escape_the_storage_root(tmp_path: Path) -> None:
    store = LocalDocumentStore(tmp_path / "documents")

    assert store.get("../outside") is None
    assert store.get("A" * 32) is None
    assert list((tmp_path / "documents").glob("*")) == []


def test_corrupt_metadata_is_rejected(tmp_path: Path, stored_document) -> None:
    content, record = stored_document
    store = LocalDocumentStore(tmp_path)
    store.save(record, content)
    record_path = tmp_path / f"{record.metadata.document_id}.json"
    record_path.write_text("{", encoding="utf-8")

    with pytest.raises(DocumentStoreError, match="could not be read"):
        store.get(record.metadata.document_id)


def test_valid_metadata_cannot_reference_another_document_id(
    tmp_path: Path,
    stored_document,
) -> None:
    content, record = stored_document
    store = LocalDocumentStore(tmp_path)
    store.save(record, content)

    record_path = tmp_path / f"{record.metadata.document_id}.json"
    payload = json.loads(record_path.read_text(encoding="utf-8"))
    payload["metadata"]["document_id"] = "0" * 32
    record_path.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(DocumentStoreError, match="metadata"):
        store.get(record.metadata.document_id)


def test_missing_source_pdf_is_reported_after_metadata_validation(
    tmp_path: Path,
    stored_document,
) -> None:
    content, record = stored_document
    store = LocalDocumentStore(tmp_path)
    store.save(record, content)
    (tmp_path / f"{record.metadata.document_id}.pdf").unlink()

    assert store.get_source_pdf(record.metadata.document_id) is None


def test_source_pdf_size_must_match_stored_metadata(
    tmp_path: Path,
    stored_document,
) -> None:
    content, record = stored_document
    store = LocalDocumentStore(tmp_path)
    store.save(record, content)
    source_path = tmp_path / f"{record.metadata.document_id}.pdf"
    source_path.write_bytes(content[:-1])

    with pytest.raises(DocumentStoreError, match="does not match"):
        store.get_source_pdf(record.metadata.document_id)


def test_symlinked_metadata_cannot_read_outside_storage(
    tmp_path: Path,
    stored_document,
) -> None:
    _, record = stored_document
    store_root = tmp_path / "documents"
    store_root.mkdir()
    outside_record = tmp_path / "outside.json"
    outside_record.write_text(record.model_dump_json(), encoding="utf-8")
    link = store_root / f"{record.metadata.document_id}.json"
    try:
        link.symlink_to(outside_record)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"Symlinks are unavailable: {exc}")

    with pytest.raises(DocumentStoreError):
        LocalDocumentStore(store_root).get(record.metadata.document_id)


def test_symlinked_source_pdf_cannot_read_outside_storage(
    tmp_path: Path,
    stored_document,
) -> None:
    content, record = stored_document
    store = LocalDocumentStore(tmp_path)
    store.save(record, content)
    source_path = tmp_path / f"{record.metadata.document_id}.pdf"
    source_path.unlink()
    outside_pdf = tmp_path / "outside.pdf"
    outside_pdf.write_bytes(content)
    try:
        source_path.symlink_to(outside_pdf)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"Symlinks are unavailable: {exc}")

    with pytest.raises(DocumentStoreError):
        store.get_source_pdf(record.metadata.document_id)


@pytest.mark.skipif(os.name == "nt", reason="POSIX mode bits are not Windows ACLs")
def test_storage_files_have_private_posix_permissions(
    tmp_path: Path,
    stored_document,
) -> None:
    content, record = stored_document
    store_root = tmp_path / "documents"
    LocalDocumentStore(store_root).save(record, content)

    assert store_root.stat().st_mode & 0o777 == 0o700
    assert (store_root / f"{record.metadata.document_id}.pdf").stat().st_mode & 0o777 == 0o600
    assert (store_root / f"{record.metadata.document_id}.json").stat().st_mode & 0o777 == 0o600


def test_failed_temporary_write_removes_partial_file(
    tmp_path: Path,
    stored_document,
    monkeypatch,
) -> None:
    content, record = stored_document
    store_root = tmp_path / "documents"

    def fail_fsync(_descriptor: int) -> None:
        raise OSError("simulated write failure")

    monkeypatch.setattr(storage.os, "fsync", fail_fsync)

    with pytest.raises(DocumentStoreError):
        LocalDocumentStore(store_root).save(record, content)

    assert list(store_root.iterdir()) == []


def test_failed_json_replace_removes_pdf_and_temporary_files(
    tmp_path: Path,
    stored_document,
    monkeypatch,
) -> None:
    content, record = stored_document
    store_root = tmp_path / "documents"
    original_replace = storage.os.replace
    replace_count = 0

    def fail_second_replace(source: Path, destination: Path) -> None:
        nonlocal replace_count
        replace_count += 1
        if replace_count == 2:
            raise OSError("simulated write failure")
        original_replace(source, destination)

    monkeypatch.setattr(storage.os, "replace", fail_second_replace)

    with pytest.raises(DocumentStoreError):
        LocalDocumentStore(store_root).save(record, content)

    assert list(store_root.iterdir()) == []
