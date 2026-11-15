import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pymupdf
import pytest

from app.services.pdf_processing import processor
from app.services.pdf_processing.lifecycle import (
    cleanup_storage,
    find_expired_document_ids,
)
from app.services.pdf_processing.storage import DocumentStoreError, LocalDocumentStore


@pytest.fixture
def document_store(tmp_path: Path, monkeypatch) -> LocalDocumentStore:
    monkeypatch.setattr(processor, "_create_ocr_provider", lambda: None)
    return LocalDocumentStore(tmp_path)


def make_document(text: str, uploaded_at: datetime):
    pdf = pymupdf.open()
    pdf.new_page().insert_text((72, 72), text)
    content = pdf.tobytes()
    pdf.close()
    record = processor.process_pdf("lifecycle.pdf", content)
    record = record.model_copy(
        update={
            "metadata": record.metadata.model_copy(
                update={"uploaded_at": uploaded_at}
            )
        }
    )
    return content, record


def save_document(
    store: LocalDocumentStore,
    text: str,
    uploaded_at: datetime,
) -> str:
    content, record = make_document(text, uploaded_at)
    store.save(record, content)
    return record.metadata.document_id


def test_retention_selects_only_expired_documents_with_valid_originals(
    document_store: LocalDocumentStore,
) -> None:
    now = datetime(2026, 11, 15, tzinfo=timezone.utc)
    expired_id = save_document(
        document_store,
        "expired",
        now - timedelta(days=91),
    )
    current_id = save_document(
        document_store,
        "current",
        now - timedelta(days=89),
    )

    assert find_expired_document_ids(document_store, 90, now) == [expired_id]
    assert find_expired_document_ids(document_store, 0, now) == []
    assert document_store.get(current_id) is not None


def test_cleanup_dry_run_and_execution_preserve_recent_and_uncertain_files(
    document_store: LocalDocumentStore,
    tmp_path: Path,
) -> None:
    now = datetime(2026, 11, 15, tzinfo=timezone.utc)
    expired_id = save_document(
        document_store,
        "expired",
        now - timedelta(days=91),
    )
    current_id = save_document(
        document_store,
        "current",
        now - timedelta(days=5),
    )
    old_temp = tmp_path / ".document-old123.pdf.tmp"
    old_temp.write_bytes(b"partial upload")
    old_timestamp = (now - timedelta(hours=48)).timestamp()
    os.utime(old_temp, (old_timestamp, old_timestamp))
    recent_temp = tmp_path / ".document-recent456.json.tmp"
    recent_temp.write_bytes(b"active write")
    incomplete_pdf = tmp_path / f"{'a' * 32}.pdf"
    incomplete_pdf.write_bytes(b"unreferenced PDF")
    unrelated = tmp_path / "operator-notes.txt"
    unrelated.write_text("keep", encoding="utf-8")

    dry_run = cleanup_storage(
        document_store,
        retention_days=90,
        orphan_grace_hours=24,
        now=now,
    )

    assert dry_run.expired_candidates == (expired_id,)
    assert dry_run.stale_temporary_candidates == (old_temp.name,)
    assert dry_run.deleted_documents == ()
    assert (tmp_path / f"{expired_id}.json").exists()
    assert old_temp.exists()

    executed = cleanup_storage(
        document_store,
        retention_days=90,
        orphan_grace_hours=24,
        execute=True,
        now=now,
    )

    assert executed.deleted_documents == (expired_id,)
    assert executed.removed_temporary_files == (old_temp.name,)
    assert not (tmp_path / f"{expired_id}.json").exists()
    assert not (tmp_path / f"{expired_id}.pdf").exists()
    assert document_store.get(current_id) is not None
    assert recent_temp.exists()
    assert incomplete_pdf.exists()
    assert unrelated.read_text(encoding="utf-8") == "keep"


def test_orphan_inspection_identifies_missing_corrupt_and_unreferenced_entries(
    document_store: LocalDocumentStore,
    tmp_path: Path,
) -> None:
    now = datetime.now(timezone.utc)
    missing_metadata_id = "a" * 32
    (tmp_path / f"{missing_metadata_id}.pdf").write_bytes(b"orphan")
    missing_pdf_id = save_document(
        document_store,
        "metadata without PDF",
        now,
    )
    (tmp_path / f"{missing_pdf_id}.pdf").unlink()
    corrupt_id = "b" * 32
    (tmp_path / f"{corrupt_id}.json").write_text("{", encoding="utf-8")
    (tmp_path / "operator-file.txt").write_text("leave alone", encoding="utf-8")

    findings = document_store.inspect_orphans()
    codes = {finding.code for finding in findings}

    assert "missing_metadata" in codes
    assert "missing_original_pdf" in codes
    assert "invalid_metadata" in codes
    assert "unreferenced_entry" in codes


def test_retention_does_not_remove_incomplete_or_unreferenced_files(
    document_store: LocalDocumentStore,
    tmp_path: Path,
) -> None:
    now = datetime.now(timezone.utc)
    incomplete_id = save_document(
        document_store,
        "incomplete old document",
        now - timedelta(days=100),
    )
    (tmp_path / f"{incomplete_id}.pdf").unlink()
    (tmp_path / f"{'c' * 32}.pdf").write_bytes(b"unreferenced")
    corrupt_metadata = tmp_path / f"{'d' * 32}.json"
    corrupt_metadata.write_text("{", encoding="utf-8")
    unrelated = tmp_path / "keep.txt"
    unrelated.write_text("keep", encoding="utf-8")

    result = cleanup_storage(
        document_store,
        retention_days=90,
        execute=True,
        now=now,
    )

    assert result.expired_candidates == ()
    assert (tmp_path / f"{incomplete_id}.json").exists()
    assert (tmp_path / f"{'c' * 32}.pdf").exists()
    assert corrupt_metadata.exists()
    assert unrelated.read_text(encoding="utf-8") == "keep"


def test_explicit_cleanup_resumes_a_tombstoned_deletion(
    document_store: LocalDocumentStore,
    tmp_path: Path,
    monkeypatch,
) -> None:
    now = datetime.now(timezone.utc)
    document_id = save_document(document_store, "interrupted delete", now)
    original_remove = document_store._remove_path

    def fail_remove(_path: Path) -> int:
        raise OSError("simulated interruption")

    monkeypatch.setattr(document_store, "_remove_path", fail_remove)
    with pytest.raises(DocumentStoreError):
        document_store.delete(document_id)
    monkeypatch.setattr(document_store, "_remove_path", original_remove)

    result = cleanup_storage(
        document_store,
        retention_days=90,
        execute=True,
        now=now,
    )

    assert result.pending_deletions == (document_id,)
    assert result.resumed_deletions == (document_id,)
    assert not list(tmp_path.iterdir())


def test_stale_temporary_symlink_is_not_followed_or_removed(
    document_store: LocalDocumentStore,
    tmp_path: Path,
) -> None:
    outside_file = tmp_path.parent / "outside-temp-content.txt"
    outside_file.write_text("external", encoding="utf-8")
    link = tmp_path / ".document-temp123.pdf.tmp"
    try:
        link.symlink_to(outside_file)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"Symlinks are unavailable: {exc}")

    result = cleanup_storage(
        document_store,
        retention_days=90,
        orphan_grace_hours=0,
        execute=True,
    )

    assert result.temporary_cleanup_failed is False
    assert any(finding.code == "unexpected_symlink" for finding in result.findings)
    assert outside_file.read_text(encoding="utf-8") == "external"
    assert link.is_symlink()
