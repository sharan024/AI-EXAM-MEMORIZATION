import shutil
import subprocess
from dataclasses import replace
from pathlib import Path

import pymupdf
import pytest
from fastapi.testclient import TestClient

from app.api.routes import documents as document_routes
from app.main import app
from app.schemas.documents import NormalizedRegion
from app.services.pdf_processing import processor
from app.services.pdf_processing.ocr import (
    OCRProcessingError,
    OCRResult,
    TesseractOCRProvider,
)
from app.services.pdf_processing.regions import process_selected_region_ocr

_create_ocr_provider = processor._create_ocr_provider


class StubOCRProvider:
    name = "test-ocr"

    def __init__(
        self,
        result: OCRResult | None = None,
        error: OCRProcessingError | None = None,
    ) -> None:
        self.result = result or OCRResult("", None, 0, 0)
        self.error = error
        self.calls: list[bytes] = []

    def extract_text(self, page_image: bytes) -> OCRResult:
        self.calls.append(page_image)
        if self.error is not None:
            raise self.error
        return self.result


def make_scanned_pdf(
    pages: list[str | None],
    dpi: int = 150,
    rotations: dict[int, int] | None = None,
) -> bytes:
    document = pymupdf.open()
    for index, text in enumerate(pages):
        page = document.new_page()
        if text:
            source = pymupdf.open()
            source_page = source.new_page()
            source_page.insert_text((72, 90), text, fontsize=18)
            image = source_page.get_pixmap(dpi=dpi).tobytes("png")
            source.close()
            page.insert_image(page.rect, stream=image)
        if rotations and index in rotations:
            page.set_rotation(rotations[index])
    content = document.tobytes()
    document.close()
    return content


def make_high_resolution_scanned_pdf(text: str) -> bytes:
    source = pymupdf.open()
    source_page = source.new_page()
    source_page.insert_text((72, 90), text, fontsize=24)
    image = source_page.get_pixmap(
        dpi=300,
        colorspace=pymupdf.csGRAY,
        alpha=False,
    ).tobytes("jpeg")
    source.close()

    document = pymupdf.open()
    page = document.new_page()
    page.insert_image(page.rect, stream=image)
    content = document.tobytes()
    document.close()
    return content


def make_embedded_scanned_region_pdf() -> bytes:
    source = pymupdf.open()
    source_page = source.new_page()
    source_page.insert_text((72, 90), "Embedded scanned engineering text", fontsize=18)
    image = source_page.get_pixmap(dpi=150).tobytes("png")
    source.close()

    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    page.insert_text((50, 80), "Selectable source text remains unchanged.")
    page.insert_image(pymupdf.Rect(50, 150, 550, 450), stream=image)
    content = document.tobytes()
    document.close()
    return content


def make_mixed_pdf() -> bytes:
    document = pymupdf.open()
    text_page = document.new_page()
    text_page.insert_text((72, 90), "Selectable first page")

    scanned_page = document.new_page()
    source = pymupdf.open()
    source_page = source.new_page()
    source_page.insert_text((72, 90), "Scanned second page", fontsize=18)
    image = source_page.get_pixmap(dpi=150).tobytes("png")
    source.close()
    scanned_page.insert_image(scanned_page.rect, stream=image)

    content = document.tobytes()
    document.close()
    return content


def make_scanned_page_image(text: str, rotation: int = 0) -> bytes:
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 90), text, fontsize=18)
    if rotation:
        page.set_rotation(rotation)
    image = page.get_pixmap(dpi=300).tobytes("png")
    document.close()
    return image


def make_scanned_table_image() -> bytes:
    document = pymupdf.open()
    page = document.new_page(width=500, height=240)
    for y in (50, 105, 160, 215):
        page.draw_line((50, y), (450, y))
    for x in (50, 180, 450):
        page.draw_line((x, 50), (x, 215))
    page.insert_text((65, 85), "Symbol", fontsize=16)
    page.insert_text((195, 85), "Meaning", fontsize=16)
    page.insert_text((65, 140), "V", fontsize=16)
    page.insert_text((195, 140), "Voltage", fontsize=16)
    page.insert_text((65, 195), "I", fontsize=16)
    page.insert_text((195, 195), "Current", fontsize=16)
    image = page.get_pixmap(dpi=300).tobytes("png")
    document.close()
    return image


def make_two_column_pdf() -> bytes:
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    page.insert_text((180, 80), "Two Column Heading", fontsize=20)
    for y, text in zip((190, 270, 350), ("Right one", "Right two", "Right three")):
        page.insert_text((330, y), text, fontsize=12)
    for y, text in zip((190, 270, 350), ("Left one", "Left two", "Left three")):
        page.insert_text((50, y), text, fontsize=12)
    content = document.tobytes()
    document.close()
    return content


def make_three_column_pdf() -> bytes:
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    for column_x, column_name in ((410, "Third"), (230, "Middle"), (50, "First")):
        for y, line in zip((190, 270, 350), ("one", "two", "three")):
            page.insert_text((column_x, y), f"{column_name} {line}", fontsize=12)
    content = document.tobytes()
    document.close()
    return content


def make_layout_table_pdf() -> bytes:
    document = pymupdf.open()
    page = document.new_page(width=500, height=700)
    for y in (250, 305, 360, 415):
        page.draw_line((50, y), (450, y))
    for x in (50, 180, 450):
        page.draw_line((x, 250), (x, 415))
    for pos, text in (
        ((65, 285), "Symbol"),
        ((195, 285), "Meaning"),
        ((65, 340), "V"),
        ((195, 340), "Voltage"),
        ((65, 395), "I"),
        ((195, 395), "Current"),
    ):
        page.insert_text(pos, text, fontsize=14)
    page.insert_text((50, 450), "Table 1. Electrical quantities", fontsize=12)
    content = document.tobytes()
    document.close()
    return content


def make_diagram_pdf() -> bytes:
    source = pymupdf.open()
    source_page = source.new_page(width=200, height=120)
    source_page.draw_rect(pymupdf.Rect(20, 20, 180, 100))
    source_page.draw_line((20, 60), (180, 60))
    source_page.insert_text((35, 50), "A", fontsize=16)
    source_page.insert_text((145, 90), "B", fontsize=16)
    image = source_page.get_pixmap(dpi=72).tobytes("png")
    source.close()

    document = pymupdf.open()
    page = document.new_page(width=500, height=700)
    page.insert_text((50, 80), "Surrounding source text")
    page.insert_image(pymupdf.Rect(80, 100, 420, 360), stream=image)
    page.insert_text((80, 390), "Figure 1. Electrical diagram", fontsize=12)
    content = document.tobytes()
    document.close()
    return content


def make_rotated_text_pdf() -> bytes:
    document = pymupdf.open()
    page = document.new_page(width=300, height=200)
    page.insert_text((40, 60), "Rotated selectable source text")
    page.set_rotation(90)
    content = document.tobytes()
    document.close()
    return content


def _tesseract_available() -> bool:
    command = shutil.which("tesseract")
    if command is None:
        return False
    try:
        result = subprocess.run(
            [command, "--list-langs"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    languages = set(result.stdout.splitlines())
    return result.returncode == 0 and {"eng", "osd"}.issubset(languages)


TESSERACT_AVAILABLE = _tesseract_available()
requires_tesseract = pytest.mark.skipif(
    not TESSERACT_AVAILABLE,
    reason="Tesseract with eng and osd data is required",
)


@pytest.fixture
def client(tmp_path, monkeypatch) -> TestClient:
    test_settings = replace(
        document_routes.settings,
        document_storage_dir=tmp_path,
    )
    monkeypatch.setattr(document_routes, "settings", test_settings)
    monkeypatch.setattr(processor, "settings", test_settings)
    monkeypatch.setattr(
        processor,
        "_create_ocr_provider",
        lambda: StubOCRProvider(),
    )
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


def test_empty_upload_is_rejected(client: TestClient) -> None:
    response = upload(client, b"")

    assert response.status_code == 400
    assert response.json()["detail"] == "The uploaded file is empty."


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


def test_page_layout_includes_dimensions_blocks_and_span_metadata(
    client: TestClient,
) -> None:
    response = upload(client, make_pdf(["Original source block"]))
    document_id = response.json()["document_id"]
    page = client.get(f"/api/documents/{document_id}/pages/1").json()

    layout = page["layout"]
    assert layout["page_width"] > 0
    assert layout["page_height"] > 0
    assert layout["reading_order_confidence"] == "reliable"
    assert layout["text_blocks"][0]["text"].strip() == "Original source block"
    assert layout["text_blocks"][0]["bbox"]["x0"] == 72
    assert layout["text_blocks"][0]["spans"][0]["font_size"] == 11
    assert "Original source block" in page["extracted_text"]


def test_two_column_reading_order_is_separate_from_original_extraction(
    client: TestClient,
) -> None:
    content = make_two_column_pdf()
    source = pymupdf.open(stream=content, filetype="pdf")
    original_text = source[0].get_text("text", sort=False)
    source.close()
    uploaded = upload(client, content)
    document_id = uploaded.json()["document_id"]
    page = client.get(f"/api/documents/{document_id}/pages/1").json()

    assert page["extracted_text"] == original_text
    assert original_text.index("Right one") < original_text.index("Left one")
    layout = page["layout"]
    assert layout["reading_order_method"] == "multi_column_geometry"
    ordered_text = [block["text"].strip() for block in layout["text_blocks"]]
    assert ordered_text == [
        "Two Column Heading",
        "Left one",
        "Left two",
        "Left three",
        "Right one",
        "Right two",
        "Right three",
    ]
    assert layout["text_blocks"][1]["column_index"] == 0
    assert layout["text_blocks"][4]["column_index"] == 1


def test_three_column_reading_order_is_left_to_right(
    client: TestClient,
) -> None:
    uploaded = upload(client, make_three_column_pdf())
    document_id = uploaded.json()["document_id"]
    page = client.get(f"/api/documents/{document_id}/pages/1").json()

    assert page["layout"]["reading_order_method"] == "multi_column_geometry"
    assert [block["text"].strip() for block in page["layout"]["text_blocks"]] == [
        "First one",
        "First two",
        "First three",
        "Middle one",
        "Middle two",
        "Middle three",
        "Third one",
        "Third two",
        "Third three",
    ]


def test_table_region_is_detected_with_caption_and_dimensions(
    client: TestClient,
) -> None:
    uploaded = upload(client, make_layout_table_pdf())
    document_id = uploaded.json()["document_id"]
    page = client.get(f"/api/documents/{document_id}/pages/1").json()

    assert len(page["layout"]["table_regions"]) == 1
    table = page["layout"]["table_regions"][0]
    assert table["row_count"] == 3
    assert table["column_count"] == 2
    assert table["detection_method"] == "pymupdf_heuristic"
    assert "Table 1. Electrical quantities" in table["caption"]
    assert "Voltage" in page["extracted_text"]


def test_embedded_diagram_region_and_caption_are_reported_for_review(
    client: TestClient,
    monkeypatch,
) -> None:
    provider = StubOCRProvider(OCRResult("should not run automatically", 95, 4, 0))
    monkeypatch.setattr(processor, "_create_ocr_provider", lambda: provider)
    uploaded = upload(client, make_diagram_pdf())
    document_id = uploaded.json()["document_id"]
    page = client.get(f"/api/documents/{document_id}/pages/1").json()

    assert len(page["layout"]["image_regions"]) == 1
    image = page["layout"]["image_regions"][0]
    assert image["candidate_for_review"] is True
    assert image["caption"].startswith("Figure 1.")
    assert "low_resolution_image_region" in {
        warning["code"] for warning in page["warnings"]
    }
    assert page["ocr_status"] == "not_needed"
    assert provider.calls == []


def test_vector_graphics_are_reported_as_uninterpreted_regions(
    client: TestClient,
) -> None:
    document = pymupdf.open()
    page = document.new_page(width=500, height=700)
    page.draw_rect(pymupdf.Rect(100, 120, 400, 320))
    page.draw_line((120, 220), (380, 220))
    page.insert_text((100, 345), "Figure 2. Flow chart", fontsize=12)
    content = document.tobytes()
    document.close()
    uploaded = upload(client, content)
    document_id = uploaded.json()["document_id"]
    result = client.get(f"/api/documents/{document_id}/pages/1").json()

    assert len(result["layout"]["vector_graphic_regions"]) == 1
    assert result["layout"]["vector_graphic_regions"][0]["drawing_count"] >= 1
    assert result["layout"]["vector_graphic_regions"][0]["caption"].startswith(
        "Figure 2."
    )


def test_unreliable_column_detection_preserves_content_order_and_warns(
    client: TestClient,
) -> None:
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    page.insert_textbox(
        pymupdf.Rect(330, 150, 520, 350),
        "Possible right one\nPossible right two\nPossible right three",
    )
    page.insert_textbox(
        pymupdf.Rect(50, 150, 240, 350),
        "Possible left one\nPossible left two\nPossible left three",
    )
    content = document.tobytes()
    document.close()
    uploaded = upload(client, content)
    document_id = uploaded.json()["document_id"]
    result = client.get(f"/api/documents/{document_id}/pages/1").json()

    assert result["layout"]["reading_order_method"] == "uncertain_source_order"
    assert [
        block["text"].strip() for block in result["layout"]["text_blocks"]
    ] == [
        "Possible right one\nPossible right two\nPossible right three",
        "Possible left one\nPossible left two\nPossible left three",
    ]
    assert "uncertain_reading_order" in {
        warning["code"] for warning in result["warnings"]
    }


def test_overlapping_text_blocks_are_flagged(client: TestClient) -> None:
    document = pymupdf.open()
    page = document.new_page()
    page.insert_textbox(pymupdf.Rect(50, 50, 250, 100), "First overlapping block")
    page.insert_textbox(pymupdf.Rect(50, 50, 250, 100), "Second overlapping block")
    content = document.tobytes()
    document.close()
    uploaded = upload(client, content)
    document_id = uploaded.json()["document_id"]
    result = client.get(f"/api/documents/{document_id}/pages/1").json()

    assert "overlapping_text_blocks" in {
        warning["code"] for warning in result["warnings"]
    }
    assert result["layout"]["reading_order_method"] == "uncertain_source_order"


def test_rotated_page_preview_and_selected_region_ocr_are_persisted(
    client: TestClient,
    monkeypatch,
) -> None:
    provider = StubOCRProvider(OCRResult("Selected region text", 92.5, 3, 0))
    monkeypatch.setattr(processor, "_create_ocr_provider", lambda: provider)
    uploaded = upload(client, make_rotated_text_pdf())
    document_id = uploaded.json()["document_id"]

    preview = client.get(
        f"/api/documents/{document_id}/pages/1/preview"
    )
    assert preview.status_code == 200
    image = pymupdf.open(stream=preview.content, filetype="png")
    image_info = image[0].get_image_info()[0]
    assert image_info["width"] == 334
    assert image_info["height"] == 500
    image.close()

    response = client.post(
        f"/api/documents/{document_id}/pages/1/ocr-regions",
        json={"region": {"x0": 0.1, "y0": 0.1, "x1": 0.9, "y1": 0.9}},
    )
    page = client.get(f"/api/documents/{document_id}/pages/1").json()

    assert response.status_code == 201
    assert response.json()["status"] == "completed"
    assert response.json()["confidence"] == 92.5
    assert len(provider.calls) == 1
    crop = pymupdf.open(stream=provider.calls[0], filetype="png")
    assert crop[0].rect.width > 0
    assert crop[0].rect.height > 0
    crop.close()
    assert page["extracted_text"].strip() == "Rotated selectable source text"
    assert page["region_ocr_results"][0]["text"] == "Selected region text"


def test_selected_region_ocr_rejects_bad_regions_and_missing_pages(
    client: TestClient,
) -> None:
    uploaded = upload(client, make_pdf(["Region validation"]))
    document_id = uploaded.json()["document_id"]

    invalid_region = client.post(
        f"/api/documents/{document_id}/pages/1/ocr-regions",
        json={"region": {"x0": 0.8, "y0": 0.1, "x1": 0.2, "y1": 0.9}},
    )
    missing_page = client.get(
        f"/api/documents/{document_id}/pages/2/preview"
    )

    assert invalid_region.status_code == 422
    assert missing_page.status_code == 404


def test_selected_region_ocr_failure_is_reported_without_persisting_text(
    client: TestClient,
    monkeypatch,
) -> None:
    provider = StubOCRProvider(error=OCRProcessingError("private engine detail"))
    monkeypatch.setattr(processor, "_create_ocr_provider", lambda: provider)
    uploaded = upload(client, make_pdf(["Selected-region failure"]))
    document_id = uploaded.json()["document_id"]

    response = client.post(
        f"/api/documents/{document_id}/pages/1/ocr-regions",
        json={"region": {"x0": 0.1, "y0": 0.1, "x1": 0.9, "y1": 0.9}},
    )
    page = client.get(f"/api/documents/{document_id}/pages/1").json()

    assert response.status_code == 503
    assert "private engine detail" not in response.text
    assert page["region_ocr_results"] == []


def test_selected_region_low_confidence_is_saved_for_review(
    client: TestClient,
    monkeypatch,
) -> None:
    provider = StubOCRProvider(OCRResult("Uncertain region text", 42, 3, 1))
    monkeypatch.setattr(processor, "_create_ocr_provider", lambda: provider)
    uploaded = upload(client, make_pdf(["Selected-region confidence"]))
    document_id = uploaded.json()["document_id"]

    response = client.post(
        f"/api/documents/{document_id}/pages/1/ocr-regions",
        json={"region": {"x0": 0.1, "y0": 0.1, "x1": 0.9, "y1": 0.9}},
    )
    saved_page = client.get(f"/api/documents/{document_id}/pages/1").json()

    assert response.status_code == 201
    assert response.json()["status"] == "requires_review"
    assert response.json()["warnings"][0]["code"] == "region_ocr_low_confidence"
    assert saved_page["region_ocr_results"][0]["text"] == "Uncertain region text"


def test_embedded_scanned_region_requires_selected_ocr_and_preserves_source(
    client: TestClient,
    monkeypatch,
) -> None:
    provider = StubOCRProvider(OCRResult("Manual region result", 92, 3, 0))
    monkeypatch.setattr(processor, "_create_ocr_provider", lambda: provider)

    uploaded = upload(client, make_embedded_scanned_region_pdf())
    document_id = uploaded.json()["document_id"]
    original_page = client.get(f"/api/documents/{document_id}/pages/1").json()

    assert original_page["extracted_text"].strip() == (
        "Selectable source text remains unchanged."
    )
    assert original_page["ocr_status"] == "not_needed"
    assert original_page["ocr_text"] is None
    assert original_page["layout"]["image_regions"][0]["candidate_for_review"] is True
    assert provider.calls == []

    response = client.post(
        f"/api/documents/{document_id}/pages/1/ocr-regions",
        json={"region": {"x0": 0.05, "y0": 0.15, "x1": 0.95, "y1": 0.6}},
    )
    saved_page = client.get(f"/api/documents/{document_id}/pages/1").json()

    assert response.status_code == 201
    assert response.json()["text"] == "Manual region result"
    assert saved_page["extracted_text"] == original_page["extracted_text"]
    assert saved_page["ocr_text"] is None
    assert saved_page["region_ocr_results"][0]["text"] == "Manual region result"
    assert len(provider.calls) == 1


@requires_tesseract
def test_tesseract_recognizes_text_from_a_selected_region() -> None:
    provider = TesseractOCRProvider(
        command=shutil.which("tesseract") or "tesseract",
        language="eng",
        timeout_seconds=30,
        minimum_confidence=60,
    )
    result = process_selected_region_ocr(
        make_pdf(["Selected region OCR integration test"]),
        1,
        NormalizedRegion(x0=0.05, y0=0.05, x1=0.95, y1=0.3),
        provider,
        processor.settings,
    )

    assert "selected region" in result.text.lower()
    assert result.provider == "tesseract"
    assert result.word_count >= 4
    assert result.confidence is not None


def test_selected_region_ocr_pixel_limit_is_enforced(
    client: TestClient,
    monkeypatch,
) -> None:
    limited_settings = replace(
        document_routes.settings,
        ocr_max_page_pixels=1,
    )
    provider = StubOCRProvider(OCRResult("not used", 95, 2, 0))
    monkeypatch.setattr(document_routes, "settings", limited_settings)
    monkeypatch.setattr(processor, "_create_ocr_provider", lambda: provider)
    uploaded = upload(client, make_pdf(["Selected-region size limit"]))
    document_id = uploaded.json()["document_id"]

    response = client.post(
        f"/api/documents/{document_id}/pages/1/ocr-regions",
        json={"region": {"x0": 0.1, "y0": 0.1, "x1": 0.9, "y1": 0.9}},
    )

    assert response.status_code == 413
    assert "OCR pixel limit" in response.json()["detail"]
    assert provider.calls == []


def test_page_preview_pixel_limit_is_enforced(
    client: TestClient,
    monkeypatch,
) -> None:
    limited_settings = replace(
        document_routes.settings,
        max_page_preview_pixels=1,
    )
    monkeypatch.setattr(document_routes, "settings", limited_settings)
    uploaded = upload(client, make_pdf(["Preview size limit"]))
    document_id = uploaded.json()["document_id"]

    response = client.get(
        f"/api/documents/{document_id}/pages/1/preview"
    )

    assert response.status_code == 413
    assert "preview pixel limit" in response.json()["detail"]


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


def test_delete_endpoint_removes_document_and_blocks_later_retrieval(
    client: TestClient,
    tmp_path: Path,
) -> None:
    document_id = upload(client, make_pdf(["Delete endpoint fixture"])).json()[
        "document_id"
    ]

    deleted = client.delete(f"/api/documents/{document_id}")
    metadata = client.get(f"/api/documents/{document_id}")
    page = client.get(f"/api/documents/{document_id}/pages/1")
    repeated = client.delete(f"/api/documents/{document_id}")

    assert deleted.status_code == 200
    assert deleted.json()["document_id"] == document_id
    assert deleted.json()["deleted"] is True
    assert deleted.json()["deleted_files"] == 2
    assert deleted.json()["deleted_at"]
    assert not (tmp_path / f"{document_id}.pdf").exists()
    assert not (tmp_path / f"{document_id}.json").exists()
    assert metadata.status_code == 404
    assert page.status_code == 404
    assert repeated.status_code == 404


def test_delete_endpoint_returns_404_for_missing_document(client: TestClient) -> None:
    response = client.delete("/api/documents/00000000000000000000000000000000")

    assert response.status_code == 404
    assert response.json()["detail"] == "Document not found."


def test_delete_failure_keeps_document_unavailable_until_retry(
    client: TestClient,
    monkeypatch,
) -> None:
    document_id = upload(client, make_pdf(["Interrupted deletion"])).json()[
        "document_id"
    ]
    original_remove = document_routes.LocalDocumentStore._remove_path
    calls = 0

    def fail_second_remove(store, path: Path) -> int:
        nonlocal calls
        calls += 1
        if calls == 2:
            raise OSError("private filesystem detail")
        return original_remove(store, path)

    monkeypatch.setattr(
        document_routes.LocalDocumentStore,
        "_remove_path",
        fail_second_remove,
    )
    failed_delete = client.delete(f"/api/documents/{document_id}")
    inaccessible = client.get(f"/api/documents/{document_id}")
    monkeypatch.setattr(
        document_routes.LocalDocumentStore,
        "_remove_path",
        original_remove,
    )
    retry = client.delete(f"/api/documents/{document_id}")

    assert failed_delete.status_code == 500
    assert failed_delete.json()["detail"] == "The document could not be deleted safely."
    assert "private filesystem detail" not in failed_delete.text
    assert inaccessible.status_code == 404
    assert retry.status_code == 200


def test_document_metadata_endpoint_returns_stored_metadata(
    client: TestClient,
) -> None:
    uploaded = upload(client, make_pdf(["Metadata test"])).json()

    response = client.get(f"/api/documents/{uploaded['document_id']}")

    assert response.status_code == 200
    assert response.json()["document_id"] == uploaded["document_id"]
    assert response.json()["page_summary"]["total_pages"] == 1


def test_corrupt_storage_returns_generic_error_without_paths(
    client: TestClient,
    tmp_path: Path,
) -> None:
    document_id = upload(client, make_pdf(["Safe error response"])).json()["document_id"]
    record_path = tmp_path / f"{document_id}.json"
    record_path.write_text("{", encoding="utf-8")

    response = client.get(f"/api/documents/{document_id}")

    assert response.status_code == 500
    assert response.json()["detail"] == "Stored document data could not be read."
    assert str(tmp_path) not in response.text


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
    assert page["ocr_status"] == "requires_review"
    assert page["warnings"][1]["code"] == "ocr_no_text"


def test_scanned_page_ocr_is_stored_separately_and_keeps_page_number(
    client: TestClient,
    monkeypatch,
) -> None:
    provider = StubOCRProvider(
        OCRResult("Recognized engineering text", 94.2, 3, 0)
    )
    monkeypatch.setattr(processor, "_create_ocr_provider", lambda: provider)

    uploaded = upload(client, make_scanned_pdf(["Recognized engineering text"]))
    assert uploaded.status_code == 201, uploaded.text
    document_id = uploaded.json()["document_id"]
    page = client.get(f"/api/documents/{document_id}/pages/1").json()

    assert uploaded.status_code == 201
    assert page["page_number"] == 1
    assert page["extracted_text"] == ""
    assert page["has_extractable_text"] is False
    assert page["ocr_text"] == "Recognized engineering text"
    assert page["ocr_status"] == "completed"
    assert page["ocr_provider"] == "test-ocr"
    assert page["ocr_confidence"] == 94.2
    assert page["ocr_word_count"] == 3
    assert len(provider.calls) == 1
    assert uploaded.json()["page_summary"]["pages_ocr_processed"] == 1


def test_mixed_pdf_runs_ocr_only_for_pages_without_selectable_text(
    client: TestClient,
    monkeypatch,
) -> None:
    provider = StubOCRProvider(
        OCRResult("Scanned second page", 91.0, 3, 0)
    )
    monkeypatch.setattr(processor, "_create_ocr_provider", lambda: provider)

    uploaded = upload(client, make_mixed_pdf())
    document_id = uploaded.json()["document_id"]
    first = client.get(f"/api/documents/{document_id}/pages/1").json()
    second = client.get(f"/api/documents/{document_id}/pages/2").json()

    assert first["extracted_text"].strip() == "Selectable first page"
    assert first["ocr_status"] == "not_needed"
    assert first["ocr_text"] is None
    assert second["page_number"] == 2
    assert second["extracted_text"] == ""
    assert second["ocr_text"] == "Scanned second page"
    assert second["ocr_status"] == "completed"
    assert len(provider.calls) == 1


def test_low_confidence_ocr_is_marked_for_review(
    client: TestClient,
    monkeypatch,
) -> None:
    provider = StubOCRProvider(
        OCRResult("Uncertain formula text", 48.5, 4, 2)
    )
    monkeypatch.setattr(processor, "_create_ocr_provider", lambda: provider)

    uploaded = upload(client, make_scanned_pdf(["Uncertain formula text"], dpi=40))
    document_id = uploaded.json()["document_id"]
    page = client.get(f"/api/documents/{document_id}/pages/1").json()

    assert page["ocr_text"] == "Uncertain formula text"
    assert page["ocr_status"] == "requires_review"
    assert page["ocr_confidence"] == 48.5
    assert page["ocr_low_confidence_word_count"] == 2
    assert page["warnings"][-1]["code"] == "ocr_low_confidence"
    assert uploaded.json()["processing_status"] == "completed_with_warnings"


def test_ocr_failure_is_reported_without_rejecting_pdf(
    client: TestClient,
    monkeypatch,
) -> None:
    provider = StubOCRProvider(error=OCRProcessingError("private engine detail"))
    monkeypatch.setattr(processor, "_create_ocr_provider", lambda: provider)

    uploaded = upload(client, make_scanned_pdf(["Scanned content"]))
    document_id = uploaded.json()["document_id"]
    page = client.get(f"/api/documents/{document_id}/pages/1").json()

    assert uploaded.status_code == 201
    assert page["ocr_status"] == "failed"
    assert page["ocr_text"] is None
    assert page["warnings"][-1]["code"] == "ocr_processing_failed"
    assert "private engine detail" not in str(page)
    assert uploaded.json()["page_summary"]["pages_ocr_failed"] == 1


def test_ocr_can_be_disabled_explicitly(client: TestClient, monkeypatch) -> None:
    disabled_settings = replace(document_routes.settings, ocr_enabled=False)
    monkeypatch.setattr(document_routes, "settings", disabled_settings)
    monkeypatch.setattr(processor, "settings", disabled_settings)
    monkeypatch.setattr(processor, "_create_ocr_provider", _create_ocr_provider)

    uploaded = upload(client, make_scanned_pdf(["Scanned but disabled"]))
    document_id = uploaded.json()["document_id"]
    page = client.get(f"/api/documents/{document_id}/pages/1").json()

    assert uploaded.json()["page_summary"]["pages_ocr_disabled"] == 1
    assert page["ocr_status"] == "disabled"
    assert page["ocr_text"] is None


def test_oversized_ocr_render_is_rejected_before_provider_call(
    client: TestClient,
    monkeypatch,
) -> None:
    limited_settings = replace(
        document_routes.settings,
        ocr_max_page_pixels=1_000_000,
    )
    provider = StubOCRProvider(OCRResult("not used", 95.0, 2, 0))
    monkeypatch.setattr(document_routes, "settings", limited_settings)
    monkeypatch.setattr(processor, "settings", limited_settings)
    monkeypatch.setattr(processor, "_create_ocr_provider", lambda: provider)

    uploaded = upload(client, make_scanned_pdf(["Large rendered page"]))
    document_id = uploaded.json()["document_id"]
    page = client.get(f"/api/documents/{document_id}/pages/1").json()

    assert page["ocr_status"] == "failed"
    assert page["ocr_text"] is None
    assert page["warnings"][-1]["code"] == "ocr_processing_failed"
    assert provider.calls == []


@requires_tesseract
def test_tesseract_recognizes_synthetic_scanned_page() -> None:
    provider = TesseractOCRProvider(
        command=shutil.which("tesseract") or "tesseract",
        language="eng",
        timeout_seconds=30,
        minimum_confidence=60,
    )
    result = provider.extract_text(
        make_scanned_page_image("Engineering OCR sample 7435HS")
    )

    assert "engineering" in result.text.lower()
    assert result.word_count >= 3
    assert result.average_confidence is not None


@requires_tesseract
def test_pdf_processor_runs_tesseract_on_a_scanned_page(monkeypatch) -> None:
    test_settings = replace(
        processor.settings,
        tesseract_cmd=shutil.which("tesseract") or "tesseract",
    )
    monkeypatch.setattr(processor, "settings", test_settings)

    record = processor.process_pdf(
        "synthetic-scan.pdf",
        make_scanned_pdf(["Source-faithful OCR integration sample"]),
    )

    page = record.pages[0]
    assert page.page_number == 1
    assert page.extracted_text == ""
    assert "source-faithful" in (page.ocr_text or "").lower()
    assert page.ocr_provider == "tesseract"
    assert page.ocr_confidence is not None


@requires_tesseract
def test_pdf_processor_runs_tesseract_on_a_high_resolution_scan(monkeypatch) -> None:
    test_settings = replace(
        processor.settings,
        tesseract_cmd=shutil.which("tesseract") or "tesseract",
    )
    monkeypatch.setattr(processor, "settings", test_settings)

    record = processor.process_pdf(
        "high-resolution-synthetic-scan.pdf",
        make_high_resolution_scanned_pdf("Engineering formulas: V = I x R"),
    )

    page = record.pages[0]
    assert page.extracted_text == ""
    assert "engineering formulas" in (page.ocr_text or "").lower()
    assert page.ocr_provider == "tesseract"
    assert page.ocr_confidence is not None
    assert page.ocr_status in {"completed", "requires_review"}


@requires_tesseract
def test_low_resolution_scan_is_flagged_for_review(monkeypatch) -> None:
    test_settings = replace(
        processor.settings,
        tesseract_cmd=shutil.which("tesseract") or "tesseract",
        ocr_min_confidence=80,
    )
    monkeypatch.setattr(processor, "settings", test_settings)

    record = processor.process_pdf(
        "low-resolution-scan.pdf",
        make_scanned_pdf(["Engineering formulas: V = I x R"], dpi=40),
    )

    page = record.pages[0]
    assert page.ocr_text
    assert page.ocr_confidence is not None
    assert page.ocr_confidence < 80 or page.ocr_low_confidence_word_count > 0
    assert page.ocr_status == "requires_review"


@requires_tesseract
def test_tesseract_handles_a_rotated_synthetic_page() -> None:
    provider = TesseractOCRProvider(
        command=shutil.which("tesseract") or "tesseract",
        language="eng",
        timeout_seconds=30,
        minimum_confidence=60,
    )
    result = provider.extract_text(
        make_scanned_page_image("Rotated engineering page", rotation=90)
    )

    assert "rotated" in result.text.lower()


@requires_tesseract
def test_tesseract_recognizes_technical_text_in_a_synthetic_table() -> None:
    provider = TesseractOCRProvider(
        command=shutil.which("tesseract") or "tesseract",
        language="eng",
        timeout_seconds=30,
        minimum_confidence=60,
    )
    result = provider.extract_text(make_scanned_table_image())

    assert "symbol" in result.text.lower()
    assert "voltage" in result.text.lower()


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
