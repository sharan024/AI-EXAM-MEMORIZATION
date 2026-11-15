from dataclasses import replace

import pymupdf
import pytest
from fastapi.testclient import TestClient

from app.api.routes import documents as document_routes
from app.main import app
from app.services.pdf_processing import processor


@pytest.fixture
def client(tmp_path, monkeypatch) -> TestClient:
    test_settings = replace(
        document_routes.settings,
        document_storage_dir=tmp_path,
    )
    monkeypatch.setattr(document_routes, "settings", test_settings)
    monkeypatch.setattr(processor, "settings", test_settings)
    return TestClient(app)


def make_pdf(pages: list[str | None]) -> bytes:
    document = pymupdf.open()
    for text in pages:
        page = document.new_page()
        if text:
            page.insert_text((72, 72), text)
    content = document.tobytes()
    document.close()
    return content


def make_zero_page_pdf() -> bytes:
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [] /Count 0 >>",
    ]
    content = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for object_number, body in enumerate(objects, start=1):
        offsets.append(len(content))
        content.extend(f"{object_number} 0 obj\n".encode())
        content.extend(body)
        content.extend(b"\nendobj\n")

    xref_offset = len(content)
    content.extend(b"xref\n0 3\n0000000000 65535 f \n")
    for offset in offsets[1:]:
        content.extend(f"{offset:010d} 00000 n \n".encode())
    content.extend(
        f"trailer\n<< /Size 3 /Root 1 0 R >>\nstartxref\n{xref_offset}\n%%EOF\n".encode()
    )
    return bytes(content)


def upload(
    client: TestClient,
    content: bytes,
    filename: str = "notes.pdf",
    content_type: str = "application/pdf",
):
    return client.post(
        "/api/documents",
        files={"file": (filename, content, content_type)},
    )


def test_upload_valid_text_pdf_returns_metadata(client: TestClient) -> None:
    response = upload(client, make_pdf(["Original source text"]))

    assert response.status_code == 201
    result = response.json()
    assert len(result["document_id"]) == 32
    assert result["original_filename"] == "notes.pdf"
    assert result["total_pages"] == 1
    assert result["processing_status"] == "completed"
    assert result["page_summary"]["pages_with_text"] == 1


def test_multipage_pdf_preserves_one_based_page_numbers(client: TestClient) -> None:
    response = upload(client, make_pdf(["First page", "Second page"]))
    document_id = response.json()["document_id"]

    first_page = client.get(f"/api/documents/{document_id}/pages/1").json()
    second_page = client.get(f"/api/documents/{document_id}/pages/2").json()

    assert response.status_code == 201
    assert first_page["page_number"] == 1
    assert second_page["page_number"] == 2
    assert "First page" in first_page["extracted_text"]
    assert "Second page" in second_page["extracted_text"]


def test_empty_zero_page_pdf_is_rejected(client: TestClient) -> None:
    response = upload(client, make_zero_page_pdf())

    assert response.status_code == 422
    assert response.json()["detail"] == "The PDF contains no pages."


def test_non_pdf_extension_is_rejected_even_for_pdf_content(client: TestClient) -> None:
    response = upload(client, make_pdf(["Text"]), filename="notes.txt")

    assert response.status_code == 415
    assert "extension" in response.json()["detail"]


def test_pdf_content_is_validated_independently_of_content_type(
    client: TestClient,
) -> None:
    response = upload(
        client,
        make_pdf(["Verified by signature and parser"]),
        content_type="application/octet-stream",
    )

    assert response.status_code == 201


def test_non_pdf_renamed_with_pdf_extension_is_rejected(client: TestClient) -> None:
    response = upload(client, b"This is not a PDF", filename="renamed.pdf")

    assert response.status_code == 400
    assert "signature" in response.json()["detail"]


def test_corrupt_pdf_with_signature_is_rejected(client: TestClient) -> None:
    response = upload(client, b"%PDF-1.7\nnot a readable PDF")

    assert response.status_code == 400
    assert "corrupted or unreadable" in response.json()["detail"]


def test_oversized_upload_is_rejected(client: TestClient, monkeypatch) -> None:
    small_limit = replace(document_routes.settings, max_upload_size_mb=1)
    monkeypatch.setattr(document_routes, "settings", small_limit)
    monkeypatch.setattr(processor, "settings", small_limit)

    response = upload(client, b"x" * (1024 * 1024 + 1))

    assert response.status_code == 413
    assert "upload limit" in response.json()["detail"]


def test_extraction_preserves_page_text_and_page_metadata(client: TestClient) -> None:
    response = upload(client, make_pdf(["Formula: E = mc²"]))
    document_id = response.json()["document_id"]

    page_response = client.get(f"/api/documents/{document_id}/pages/1")

    assert page_response.status_code == 200
    page = page_response.json()
    assert page["page_number"] == 1
    assert page["status"] == "extracted"
    assert page["has_extractable_text"] is True
    assert "Formula: E = mc²" in page["extracted_text"]


def test_original_pdf_and_extraction_are_stored_locally(
    client: TestClient,
    tmp_path,
) -> None:
    content = make_pdf(["Retained source text"])
    response = upload(client, content)
    document_id = response.json()["document_id"]

    assert (tmp_path / f"{document_id}.pdf").read_bytes() == content
    assert (tmp_path / f"{document_id}.json").is_file()
    reloaded = document_routes._store().get(document_id)
    assert reloaded is not None
    assert "Retained source text" in reloaded.pages[0].extracted_text


def test_document_metadata_endpoint_returns_stored_metadata(
    client: TestClient,
) -> None:
    uploaded = upload(client, make_pdf(["Metadata test"])).json()

    response = client.get(f"/api/documents/{uploaded['document_id']}")

    assert response.status_code == 200
    assert response.json()["document_id"] == uploaded["document_id"]
    assert response.json()["page_summary"]["total_pages"] == 1


def test_filename_path_is_not_used_for_storage_or_returned(client: TestClient) -> None:
    response = upload(client, make_pdf(["Safe storage"]), filename="..\\..\\notes.pdf")

    assert response.status_code == 201
    assert response.json()["original_filename"] == "notes.pdf"


def test_page_retrieval_returns_404_for_missing_document(client: TestClient) -> None:
    response = client.get(
        "/api/documents/00000000000000000000000000000000/pages/1"
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Document not found."


def test_page_retrieval_returns_404_for_missing_page(client: TestClient) -> None:
    document_id = upload(client, make_pdf(["Only page"])).json()["document_id"]

    response = client.get(f"/api/documents/{document_id}/pages/2")

    assert response.status_code == 404
    assert response.json()["detail"] == "Page not found."


def test_blank_page_is_marked_as_requiring_ocr(client: TestClient) -> None:
    response = upload(client, make_pdf([None]))
    document = response.json()
    page = client.get(
        f"/api/documents/{document['document_id']}/pages/1"
    ).json()

    assert document["processing_status"] == "completed_with_warnings"
    assert document["page_summary"]["pages_requiring_ocr"] == 1
    assert page["status"] == "requires_ocr"
    assert page["has_extractable_text"] is False
    assert page["warnings"][0]["code"] == "no_extractable_text"


def test_password_protected_pdf_is_rejected(client: TestClient) -> None:
    document = pymupdf.open()
    document.new_page()
    content = document.tobytes(
        encryption=pymupdf.PDF_ENCRYPT_AES_256,
        owner_pw="owner",
        user_pw="reader",
    )
    document.close()

    response = upload(client, content)

    assert response.status_code == 422
    assert "Password-protected" in response.json()["detail"]


def test_configured_page_limit_is_enforced(client: TestClient, monkeypatch) -> None:
    small_page_limit = replace(document_routes.settings, max_pdf_pages=1)
    monkeypatch.setattr(document_routes, "settings", small_page_limit)
    monkeypatch.setattr(processor, "settings", small_page_limit)

    response = upload(client, make_pdf(["One", "Two"]))

    assert response.status_code == 413
    assert "page limit" in response.json()["detail"]


def test_outline_distinguishes_typographic_heuristic(client: TestClient) -> None:
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 72), "Chapter One", fontsize=24, fontname="hebo")
    page.insert_text((72, 120), "Ordinary body text.", fontsize=11)
    content = document.tobytes()
    document.close()

    document_id = upload(client, content).json()["document_id"]
    outline = client.get(f"/api/documents/{document_id}/outline").json()

    assert outline["detection_method"] == "typographic_heuristic"
    assert outline["is_confirmed_document_structure"] is False
    assert outline["headings"][0] == {
        "text": "Chapter One",
        "page_number": 1,
        "level": 1,
    }


def test_embedded_pdf_outline_is_returned_as_document_outline(
    client: TestClient,
) -> None:
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 72), "Section content")
    document.set_toc(
        [
            [1, "Embedded Chapter", 1],
            [2, "Embedded Section", 1],
        ]
    )
    content = document.tobytes()
    document.close()

    document_id = upload(client, content).json()["document_id"]
    outline = client.get(f"/api/documents/{document_id}/outline").json()

    assert outline["detection_method"] == "embedded_pdf_outline"
    assert outline["is_confirmed_document_structure"] is True
    assert outline["headings"][0]["text"] == "Embedded Chapter"
    assert outline["headings"][1] == {
        "text": "Embedded Section",
        "page_number": 1,
        "level": 2,
    }
