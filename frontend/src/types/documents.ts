export type PageExtractionStatus =
  | "extracted"
  | "requires_ocr"
  | "extraction_error";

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
