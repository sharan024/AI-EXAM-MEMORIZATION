export type PageExtractionStatus =
  | "extracted"
  | "requires_ocr"
  | "extraction_error";

export type PageOCRStatus =
  | "not_needed"
  | "disabled"
  | "completed"
  | "requires_review"
  | "failed";

export interface ExtractionWarning {
  code: string;
  message: string;
  page_number: number | null;
}

export interface BoundingBox {
  x0: number;
  y0: number;
  x1: number;
  y1: number;
}

export interface TextSpan {
  text: string;
  bbox: BoundingBox;
  font_name: string | null;
  font_size: number | null;
  font_flags: number | null;
  color: number | null;
}

export interface TextBlock {
  block_index: number;
  reading_order_index: number;
  column_index: number | null;
  text: string;
  bbox: BoundingBox;
  spans: TextSpan[];
}

export interface ImageRegion {
  region_id: string;
  bbox: BoundingBox;
  pixel_width: number;
  pixel_height: number;
  xref: number | null;
  effective_dpi_x: number | null;
  effective_dpi_y: number | null;
  area_ratio: number;
  candidate_for_review: boolean;
  possible_duplicate_text: boolean;
  caption: string | null;
}

export interface TableRegion {
  bbox: BoundingBox;
  row_count: number;
  column_count: number;
  detection_method: "pymupdf_heuristic";
  caption: string | null;
}

export interface VectorGraphicRegion {
  region_id: string;
  bbox: BoundingBox;
  drawing_count: number;
  caption: string | null;
}

export interface PageLayout {
  page_width: number;
  page_height: number;
  reading_order_method:
    | "source_order"
    | "single_column_geometry"
    | "multi_column_geometry"
    | "uncertain_source_order";
  reading_order_confidence: "reliable" | "uncertain" | "not_applicable";
  text_blocks: TextBlock[];
  image_regions: ImageRegion[];
  table_regions: TableRegion[];
  vector_graphic_regions: VectorGraphicRegion[];
}

export interface NormalizedRegion {
  x0: number;
  y0: number;
  x1: number;
  y1: number;
}

export interface RegionOCRResult {
  region_id: string;
  region: NormalizedRegion;
  provider: string;
  status: "completed" | "requires_review";
  text: string;
  confidence: number | null;
  word_count: number;
  low_confidence_word_count: number;
  warnings: ExtractionWarning[];
}

export interface PageSummary {
  total_pages: number;
  pages_with_text: number;
  pages_requiring_ocr: number;
  pages_with_errors: number;
  pages_ocr_processed: number;
  pages_ocr_requiring_review: number;
  pages_ocr_failed: number;
  pages_ocr_disabled: number;
}

export interface PDFMetadata {
  title: string | null;
  author: string | null;
  subject: string | null;
  creator: string | null;
  producer: string | null;
  creation_date: string | null;
  modification_date: string | null;
}

export interface DocumentMetadata {
  document_id: string;
  original_filename: string;
  file_size_bytes: number;
  total_pages: number;
  processing_status: "completed" | "completed_with_warnings";
  uploaded_at: string;
  pdf_metadata: PDFMetadata;
  page_summary: PageSummary;
  warnings: ExtractionWarning[];
}

export interface DocumentDeletionResult {
  document_id: string;
  deleted: boolean;
  deleted_files: number;
  deleted_at: string;
}

export interface PageExtraction {
  page_number: number;
  extracted_text: string;
  status: PageExtractionStatus;
  has_extractable_text: boolean;
  warnings: ExtractionWarning[];
  ocr_status: PageOCRStatus;
  ocr_text: string | null;
  ocr_provider: string | null;
  ocr_confidence: number | null;
  ocr_word_count: number;
  ocr_low_confidence_word_count: number;
  layout: PageLayout | null;
  region_ocr_results: RegionOCRResult[];
  document_id: string;
  original_filename: string;
  total_pages: number;
}

export interface DetectedHeading {
  text: string;
  page_number: number;
  level: number;
}

export interface DocumentOutline {
  document_id: string;
  detection_method:
    | "embedded_pdf_outline"
    | "typographic_heuristic"
    | "none";
  is_confirmed_document_structure: boolean;
  headings: DetectedHeading[];
}
