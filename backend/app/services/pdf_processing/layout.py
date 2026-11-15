import re
import statistics
from collections.abc import Iterable
from typing import Any

import pymupdf

from app.schemas.documents import (
    BoundingBox,
    ExtractionWarning,
    ImageRegion,
    PageLayout,
    ReadingOrderConfidence,
    ReadingOrderMethod,
    TableRegion,
    TextBlock,
    TextSpan,
    VectorGraphicRegion,
)

_CAPTION_PREFIX = re.compile(r"^\s*(?:fig(?:ure)?\.?\s*\d+|table\s+\d+)\b", re.IGNORECASE)
_MAX_VECTOR_REGIONS = 100
_MIN_COLUMN_GAP_RATIO = 0.14


def _bbox(values: Iterable[float]) -> BoundingBox:
    x0, y0, x1, y1 = values
    return BoundingBox(x0=x0, y0=y0, x1=x1, y1=y1)


def _bbox_values(rect: pymupdf.Rect | tuple[float, ...]) -> tuple[float, float, float, float]:
    return float(rect[0]), float(rect[1]), float(rect[2]), float(rect[3])


def _area(bbox: tuple[float, float, float, float]) -> float:
    return max(0.0, bbox[2] - bbox[0]) * max(0.0, bbox[3] - bbox[1])


def _intersection_ratio(
    first: tuple[float, float, float, float],
    second: tuple[float, float, float, float],
) -> float:
    intersection = _area(
        (
            max(first[0], second[0]),
            max(first[1], second[1]),
            min(first[2], second[2]),
            min(first[3], second[3]),
        )
    )
    denominator = min(_area(first), _area(second))
    return intersection / denominator if denominator else 0.0


def _overlapping_blocks(blocks: list[dict[str, Any]]) -> bool:
    block_boxes = [block["bbox"] for block in blocks]
    span_boxes = [
        (
            span.bbox.x0,
            span.bbox.y0,
            span.bbox.x1,
            span.bbox.y1,
        )
        for block in blocks
        for span in block["spans"]
    ]
    return _has_overlap(block_boxes) or _has_overlap(span_boxes)


def _has_overlap(boxes: list[tuple[float, float, float, float]]) -> bool:
    active: list[tuple[float, float, float, float]] = []
    for current in sorted(boxes, key=lambda bbox: bbox[1]):
        active = [previous for previous in active if previous[3] > current[1]]
        for previous in active:
            if previous[2] <= current[0] or current[2] <= previous[0]:
                continue
            if _intersection_ratio(previous, current) >= 0.25:
                return True
        active.append(current)
    return False


def _make_text_blocks(page: pymupdf.Page) -> list[dict[str, Any]]:
    page_dict = page.get_text("dict", sort=False)
    blocks: list[dict[str, Any]] = []
    for block_index, raw_block in enumerate(page_dict.get("blocks", [])):
        if raw_block.get("type") != 0:
            continue

        raw_spans = [
            span
            for line in raw_block.get("lines", [])
            for span in line.get("spans", [])
        ]
        spans = [
            TextSpan(
                text=str(span.get("text", "")),
                bbox=_bbox(span.get("bbox", raw_block.get("bbox", (0, 0, 0, 0)))),
                font_name=span.get("font"),
                font_size=span.get("size"),
                font_flags=span.get("flags"),
                color=span.get("color"),
            )
            for span in raw_spans
        ]
        text = "\n".join(
            "".join(str(span.get("text", "")) for span in line.get("spans", []))
            for line in raw_block.get("lines", [])
        )
        bbox = _bbox(raw_block.get("bbox", (0, 0, 0, 0)))
        blocks.append(
            {
                "block_index": block_index,
                "text": text,
                "bbox": _bbox_values(raw_block.get("bbox", (0, 0, 0, 0))),
                "spans": spans,
                "font_sizes": [
                    float(span.get("size", 0))
                    for span in raw_spans
                    if span.get("text", "").strip() and span.get("size") is not None
                ],
                "font_flags": [int(span.get("flags", 0)) for span in raw_spans],
                "model_bbox": bbox,
            }
        )
    return blocks


def _heading_indices(blocks: list[dict[str, Any]]) -> set[int]:
    sizes = [size for block in blocks for size in block["font_sizes"] if size > 0]
    if not sizes:
        return set()
    median_size = statistics.median(sizes)
    headings: set[int] = set()
    for index, block in enumerate(blocks):
        sizes = block["font_sizes"]
        largest_size = max(sizes, default=0)
        is_bold = any(flags & 16 for flags in block["font_flags"])
        if largest_size >= median_size * 1.2 or (
            is_bold and largest_size >= median_size * 1.05
        ):
            headings.add(index)
    return headings


def _column_groups(
    blocks: list[dict[str, Any]],
    page_width: float,
    page_height: float,
    heading_indices: set[int],
) -> list[list[int]] | None:
    candidates = [
        index
        for index, block in enumerate(blocks)
        if index not in heading_indices
        and block["bbox"][2] - block["bbox"][0] < page_width * 0.72
    ]
    ordered = sorted(candidates, key=lambda index: blocks[index]["bbox"][0])
    if len(ordered) < 4:
        return None

    clusters: list[list[int]] = [[ordered[0]]]
    for index in ordered[1:]:
        previous = clusters[-1][-1]
        gap = blocks[index]["bbox"][0] - blocks[previous]["bbox"][0]
        if gap >= page_width * _MIN_COLUMN_GAP_RATIO:
            clusters.append([index])
        else:
            clusters[-1].append(index)

    if len(clusters) < 2 or len(clusters) > 3 or any(len(group) < 2 for group in clusters):
        return None

    vertical_ranges = [
        (
            min(blocks[index]["bbox"][1] for index in group),
            max(blocks[index]["bbox"][3] for index in group),
        )
        for group in clusters
    ]
    overlap_start = max(start for start, _ in vertical_ranges)
    overlap_end = min(end for _, end in vertical_ranges)
    if overlap_end - overlap_start < max(72.0, page_height * 0.15):
        return None

    horizontal_ranges = [
        (
            min(blocks[index]["bbox"][0] for index in group),
            max(blocks[index]["bbox"][2] for index in group),
        )
        for group in clusters
    ]
    for first, second in zip(horizontal_ranges, horizontal_ranges[1:]):
        if first[1] > second[0] + page_width * 0.08:
            return None

    return clusters


def _has_possible_columns(
    blocks: list[dict[str, Any]],
    page_width: float,
    page_height: float,
    heading_indices: set[int],
) -> bool:
    candidates = [
        block["bbox"]
        for index, block in enumerate(blocks)
        if index not in heading_indices
        and block["bbox"][2] - block["bbox"][0] < page_width * 0.72
    ]
    ordered = sorted(candidates, key=lambda bbox: bbox[0])
    prefix_min_y = [ordered[0][1]] if ordered else []
    prefix_max_y = [ordered[0][3]] if ordered else []
    for bbox in ordered[1:]:
        prefix_min_y.append(min(prefix_min_y[-1], bbox[1]))
        prefix_max_y.append(max(prefix_max_y[-1], bbox[3]))
    suffix_min_y = [0.0] * len(ordered)
    suffix_max_y = [0.0] * len(ordered)
    for index in range(len(ordered) - 1, -1, -1):
        if index == len(ordered) - 1:
            suffix_min_y[index] = ordered[index][1]
            suffix_max_y[index] = ordered[index][3]
        else:
            suffix_min_y[index] = min(suffix_min_y[index + 1], ordered[index][1])
            suffix_max_y[index] = max(suffix_max_y[index + 1], ordered[index][3])
    for split in range(1, len(ordered)):
        if (
            ordered[split][0] - ordered[split - 1][0]
            < page_width * _MIN_COLUMN_GAP_RATIO
        ):
            continue
        overlap_start = max(
            prefix_min_y[split - 1],
            suffix_min_y[split],
        )
        overlap_end = min(
            prefix_max_y[split - 1],
            suffix_max_y[split],
        )
        if overlap_end - overlap_start < min(8.0, page_height * 0.02):
            continue
        return True
    return False


def _reading_order(
    blocks: list[dict[str, Any]],
    page_width: float,
    page_height: float,
    has_overlap: bool,
) -> tuple[list[int], list[int | None], ReadingOrderMethod, ReadingOrderConfidence]:
    original = list(range(len(blocks)))
    if not blocks:
        return original, [], "source_order", "not_applicable"
    if has_overlap:
        return original, [None] * len(blocks), "uncertain_source_order", "uncertain"

    headings = _heading_indices(blocks)
    groups = _column_groups(blocks, page_width, page_height, headings)
    if groups is None:
        if _has_possible_columns(blocks, page_width, page_height, headings):
            return original, [None] * len(blocks), "uncertain_source_order", "uncertain"
        ordered = sorted(
            original,
            key=lambda index: (
                blocks[index]["bbox"][1],
                blocks[index]["bbox"][0],
                blocks[index]["block_index"],
            ),
        )
        return ordered, [None] * len(blocks), "single_column_geometry", "reliable"

    column_for_block = {
        index: column_index
        for column_index, group in enumerate(groups)
        for index in group
    }
    group_ranges = [
        (
            min(blocks[index]["bbox"][0] for index in group),
            max(blocks[index]["bbox"][2] for index in group),
            min(blocks[index]["bbox"][1] for index in group),
            max(blocks[index]["bbox"][3] for index in group),
        )
        for group in groups
    ]
    body_start = min(bounds[2] for bounds in group_ranges)
    body_end = max(bounds[3] for bounds in group_ranges)
    prefix: list[int] = []
    suffix: list[int] = []
    spanning: list[int] = []

    for index, block in enumerate(blocks):
        if index in column_for_block:
            continue
        x0, y0, x1, y1 = block["bbox"]
        if y1 <= body_start + page_height * 0.04:
            prefix.append(index)
        elif y0 >= body_end - page_height * 0.04:
            suffix.append(index)
        elif index in headings and x0 <= group_ranges[0][1] and x1 >= group_ranges[-1][0]:
            spanning.append(index)
        else:
            return original, [None] * len(blocks), "uncertain_source_order", "uncertain"

    if spanning:
        return original, [None] * len(blocks), "uncertain_source_order", "uncertain"

    key = lambda index: (blocks[index]["bbox"][1], blocks[index]["bbox"][0])
    ordered = sorted(prefix, key=key)
    for group in groups:
        ordered.extend(sorted(group, key=key))
    ordered.extend(sorted(suffix, key=key))
    if len(ordered) != len(blocks):
        return original, [None] * len(blocks), "uncertain_source_order", "uncertain"
    columns = [column_for_block.get(index) for index in range(len(blocks))]
    return ordered, columns, "multi_column_geometry", "reliable"


def _caption_for_bbox(
    bbox: tuple[float, float, float, float],
    blocks: list[dict[str, Any]],
) -> str | None:
    matches: list[tuple[float, str]] = []
    for block in blocks:
        text = block["text"]
        if not _CAPTION_PREFIX.match(text):
            continue
        caption_bbox = block["bbox"]
        horizontal_overlap = max(0.0, min(bbox[2], caption_bbox[2]) - max(bbox[0], caption_bbox[0]))
        if horizontal_overlap < min(bbox[2] - bbox[0], caption_bbox[2] - caption_bbox[0]) * 0.2:
            continue
        vertical_distance = min(
            abs(caption_bbox[1] - bbox[3]),
            abs(bbox[1] - caption_bbox[3]),
        )
        if vertical_distance <= 72:
            matches.append((vertical_distance, text))
    return min(matches, default=(0, None), key=lambda item: item[0])[1]


def _image_regions(
    page: pymupdf.Page,
    page_width: float,
    page_height: float,
    blocks: list[dict[str, Any]],
    has_text: bool,
    page_number: int,
) -> tuple[list[ImageRegion], list[ExtractionWarning]]:
    warnings: list[ExtractionWarning] = []
    regions: list[ImageRegion] = []
    page_area = page_width * page_height
    for index, image in enumerate(page.get_image_info(xrefs=True)):
        bbox = _bbox_values(image.get("bbox", (0, 0, 0, 0)))
        image_area = _area(bbox)
        area_ratio = min(1.0, image_area / page_area) if page_area else 0.0
        bbox_width = bbox[2] - bbox[0]
        bbox_height = bbox[3] - bbox[1]
        pixel_width = int(image.get("width", 0))
        pixel_height = int(image.get("height", 0))
        dpi_x = pixel_width * 72 / bbox_width if bbox_width > 0 else None
        dpi_y = pixel_height * 72 / bbox_height if bbox_height > 0 else None
        candidate = area_ratio >= 0.05 and pixel_width >= 200 and pixel_height >= 120
        duplicate = has_text and area_ratio >= 0.65
        region = ImageRegion(
            region_id=f"image-{index + 1}",
            bbox=_bbox(bbox),
            pixel_width=pixel_width,
            pixel_height=pixel_height,
            xref=image.get("xref") or None,
            effective_dpi_x=round(dpi_x, 1) if dpi_x is not None else None,
            effective_dpi_y=round(dpi_y, 1) if dpi_y is not None else None,
            area_ratio=area_ratio,
            candidate_for_review=candidate,
            possible_duplicate_text=duplicate,
            caption=_caption_for_bbox(bbox, blocks),
        )
        regions.append(region)
        if candidate and min(dpi_x or 0, dpi_y or 0) < 120:
            warnings.append(
                ExtractionWarning(
                    code="low_resolution_image_region",
                    message="A potentially text-bearing image region has low effective resolution; inspect it before OCR.",
                    page_number=page_number,
                )
            )
        if duplicate:
            warnings.append(
                ExtractionWarning(
                    code="possible_duplicate_extraction",
                    message="A large image overlaps a page that also has selectable text; compare the image and extracted text before OCR.",
                    page_number=page_number,
                )
            )
    return regions, warnings


def _table_regions(
    page: pymupdf.Page,
    blocks: list[dict[str, Any]],
) -> list[TableRegion]:
    if not blocks and not page.get_drawings():
        return []
    found = page.find_tables()
    return [
        TableRegion(
            bbox=_bbox(table.bbox),
            row_count=table.row_count,
            column_count=table.col_count,
            caption=_caption_for_bbox(_bbox_values(table.bbox), blocks),
        )
        for table in found.tables
    ]


def _vector_regions(
    page: pymupdf.Page,
    page_width: float,
    page_height: float,
    tables: list[TableRegion],
    blocks: list[dict[str, Any]],
) -> list[VectorGraphicRegion]:
    page_area = page_width * page_height
    candidates: list[tuple[tuple[float, float, float, float], int]] = []
    for drawing in page.get_drawings():
        rect = drawing.get("rect")
        if rect is None:
            continue
        bbox = _bbox_values(rect)
        if _area(bbox) < page_area * 0.015:
            continue
        if any(
            _intersection_ratio(bbox, _bbox_values(table.bbox)) >= 0.4
            for table in tables
        ):
            continue
        candidates.append((bbox, 1))

    groups: list[tuple[tuple[float, float, float, float], int]] = []
    for bbox, count in candidates:
        for index, (current, current_count) in enumerate(groups):
            expanded = (
                current[0] - 12,
                current[1] - 12,
                current[2] + 12,
                current[3] + 12,
            )
            if _intersection_ratio(bbox, expanded) > 0:
                groups[index] = (
                    (
                        min(current[0], bbox[0]),
                        min(current[1], bbox[1]),
                        max(current[2], bbox[2]),
                        max(current[3], bbox[3]),
                    ),
                    current_count + count,
                )
                break
        else:
            groups.append((bbox, count))

    regions = [
        VectorGraphicRegion(
            region_id=f"vector-{index + 1}",
            bbox=_bbox(bbox),
            drawing_count=count,
            caption=_caption_for_bbox(bbox, blocks),
        )
        for index, (bbox, count) in enumerate(groups[:_MAX_VECTOR_REGIONS])
    ]
    return regions


def analyze_page_layout(
    page: pymupdf.Page,
    page_number: int,
    has_text: bool,
) -> tuple[PageLayout, list[ExtractionWarning]]:
    page_width = float(page.rect.width)
    page_height = float(page.rect.height)
    blocks = _make_text_blocks(page)
    has_overlap = _overlapping_blocks(blocks)
    order, columns, method, confidence = _reading_order(
        blocks,
        page_width,
        page_height,
        has_overlap,
    )
    text_blocks = [
        TextBlock(
            block_index=blocks[index]["block_index"],
            reading_order_index=reading_index,
            column_index=columns[index],
            text=blocks[index]["text"],
            bbox=blocks[index]["model_bbox"],
            spans=blocks[index]["spans"],
        )
        for reading_index, index in enumerate(order)
    ]

    warnings: list[ExtractionWarning] = []
    if has_overlap:
        warnings.append(
            ExtractionWarning(
                code="overlapping_text_blocks",
                message="Text blocks overlap; the original PDF content order is retained for review.",
                page_number=page_number,
            )
        )
    if confidence == "uncertain":
        warnings.append(
            ExtractionWarning(
                code="uncertain_reading_order",
                message="Layout analysis could not establish a reliable visual reading order; the original PDF content order is retained.",
                page_number=page_number,
            )
        )

    images, image_warnings = _image_regions(
        page,
        page_width,
        page_height,
        blocks,
        has_text,
        page_number,
    )
    warnings.extend(image_warnings)

    try:
        tables = _table_regions(page, blocks)
    except (RuntimeError, ValueError):
        tables = []
        warnings.append(
            ExtractionWarning(
                code="table_detection_failed",
                message="Table-region detection failed; page text and image metadata are unchanged.",
                page_number=page_number,
            )
        )
    try:
        vector_regions = _vector_regions(
            page,
            page_width,
            page_height,
            tables,
            blocks,
        )
    except RuntimeError:
        vector_regions = []
        warnings.append(
            ExtractionWarning(
                code="vector_region_detection_failed",
                message="Vector-graphic region detection failed; page text and image metadata are unchanged.",
                page_number=page_number,
            )
        )

    return (
        PageLayout(
            page_width=page_width,
            page_height=page_height,
            reading_order_method=method,
            reading_order_confidence=confidence,
            text_blocks=text_blocks,
            image_regions=images,
            table_regions=tables,
            vector_graphic_regions=vector_regions,
        ),
        warnings,
    )
