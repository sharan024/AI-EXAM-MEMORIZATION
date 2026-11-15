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
