import { useEffect, useRef, useState, type FormEvent } from "react";

import {
  deleteDocument,
  getDocumentOutline,
  getDocumentPage,
  uploadDocument,
} from "../services/documents";
import PageLayoutDetails from "./PageLayoutDetails";
import SelectedRegionOCR from "./SelectedRegionOCR";
import type {
  DocumentMetadata,
  DocumentOutline,
  PageExtraction,
} from "../types/documents";

function formatFileSize(size: number): string {
  return size < 1024 * 1024
    ? `${(size / 1024).toFixed(0)} KB`
    : `${(size / (1024 * 1024)).toFixed(1)} MB`;
}

function getErrorMessage(error: unknown): string {
  return error instanceof Error ? error.message : "The request could not be completed.";
}

function DocumentWorkspace() {
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [document, setDocument] = useState<DocumentMetadata | null>(null);
  const [page, setPage] = useState<PageExtraction | null>(null);
  const [outline, setOutline] = useState<DocumentOutline | null>(null);
  const [currentPage, setCurrentPage] = useState(1);
  const [isUploading, setIsUploading] = useState(false);
  const [isLoadingPage, setIsLoadingPage] = useState(false);
  const [isConfirmingDeletion, setIsConfirmingDeletion] = useState(false);
  const [isDeleting, setIsDeleting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [pageError, setPageError] = useState<string | null>(null);
  const [outlineError, setOutlineError] = useState<string | null>(null);
  const [inputKey, setInputKey] = useState(0);
  const deleteRequestInProgress = useRef(false);
  const deleteDialogRef = useRef<HTMLDialogElement | null>(null);

  useEffect(() => {
    const dialog = deleteDialogRef.current;
    if (!dialog) {
      return;
    }
    if (isConfirmingDeletion && !dialog.open) {
      dialog.showModal();
    } else if (!isConfirmingDeletion && dialog.open) {
      dialog.close();
    }
  }, [isConfirmingDeletion]);

  useEffect(() => {
    if (!document) {
      return;
    }

    let active = true;
    setPage(null);
    setPageError(null);
    setIsLoadingPage(true);

    getDocumentPage(document.document_id, currentPage)
      .then((result) => {
        if (active) {
          setPage(result);
        }
      })
      .catch((requestError: unknown) => {
        if (active) {
          setPageError(getErrorMessage(requestError));
        }
      })
      .finally(() => {
        if (active) {
          setIsLoadingPage(false);
        }
      });

    return () => {
      active = false;
    };
  }, [document, currentPage]);

  useEffect(() => {
    if (!document) {
      setOutline(null);
      return;
    }

    let active = true;
    setOutline(null);
    setOutlineError(null);
    getDocumentOutline(document.document_id)
      .then((result) => {
        if (active) {
          setOutline(result);
        }
      })
      .catch((requestError: unknown) => {
        if (active) {
          setOutlineError(getErrorMessage(requestError));
        }
      });

    return () => {
      active = false;
    };
  }, [document]);

  async function handleUpload(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selectedFile || isUploading || isDeleting) {
      return;
    }

    setError(null);
    setStatusMessage(null);
    setIsUploading(true);
    try {
      const uploaded = await uploadDocument(selectedFile);
      setDocument(uploaded);
      setCurrentPage(1);
      setSelectedFile(null);
      setInputKey((key) => key + 1);
      setIsConfirmingDeletion(false);
    } catch (uploadError: unknown) {
      setError(getErrorMessage(uploadError));
    } finally {
      setIsUploading(false);
    }
  }

  async function handleDeleteDocument() {
    if (!document || isDeleting || deleteRequestInProgress.current) {
      return;
    }

    deleteRequestInProgress.current = true;
    setDeleteError(null);
    setStatusMessage(null);
    setIsDeleting(true);
    try {
      const result = await deleteDocument(document.document_id);
      if (!result.deleted) {
        throw new Error("The document was not deleted.");
      }
      setDocument(null);
      setPage(null);
      setOutline(null);
      setCurrentPage(1);
      setPageError(null);
      setOutlineError(null);
      setError(null);
      setIsConfirmingDeletion(false);
      setStatusMessage(`Deleted ${document.original_filename}.`);
    } catch (deleteRequestError: unknown) {
      setDeleteError(getErrorMessage(deleteRequestError));
    } finally {
      deleteRequestInProgress.current = false;
      setIsDeleting(false);
    }
  }

  return (
    <section
      className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm sm:p-8"
      aria-labelledby="document-workspace-title"
    >
      <div>
        <p className="text-sm font-medium text-emerald-800">Source reader</p>
        <h2 id="document-workspace-title" className="mt-1 text-xl font-semibold">
          Upload a course PDF
        </h2>
        <p className="mt-2 text-sm leading-6 text-slate-600">
          Selectable text is preserved as extracted. Scanned-page OCR is shown
          separately and should be checked against the PDF.
        </p>
      </div>

      <form className="mt-6" onSubmit={handleUpload}>
        <label
          className="flex min-h-32 cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed border-slate-300 bg-slate-50 px-5 py-6 text-center transition hover:border-emerald-700"
          htmlFor="pdf-upload"
        >
          <span className="text-sm font-semibold text-slate-800">
            {selectedFile ? selectedFile.name : "Choose a PDF to get started"}
          </span>
          <span className="mt-1 text-xs text-slate-500">
            PDF files only. Upload and page limits are enforced by the server.
          </span>
          <input
            key={inputKey}
            id="pdf-upload"
            className="sr-only"
            type="file"
            accept=".pdf,application/pdf"
            onChange={(event) => {
              setSelectedFile(event.target.files?.[0] ?? null);
              setError(null);
              setStatusMessage(null);
            }}
            disabled={isDeleting}
          />
        </label>
        <div className="mt-4 flex flex-wrap items-center gap-3">
          <button
            className="rounded-lg bg-emerald-800 px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-emerald-900 disabled:cursor-not-allowed disabled:opacity-50"
            type="submit"
            disabled={!selectedFile || isUploading || isDeleting}
          >
            {isUploading ? "Uploading and extracting…" : "Upload and extract"}
          </button>
          {isUploading && (
            <span className="text-sm text-slate-600" role="status" aria-live="polite">
              Processing your PDF…
            </span>
          )}
        </div>
      </form>

      {error && (
        <p className="mt-4 rounded-lg bg-rose-50 px-4 py-3 text-sm text-rose-800" role="alert">
          {error}
        </p>
      )}
      {statusMessage && (
        <p className="mt-4 rounded-lg bg-emerald-50 px-4 py-3 text-sm text-emerald-900" role="status">
          {statusMessage}
        </p>
      )}

      {document && (
        <div className="mt-8 border-t border-slate-200 pt-6">
          <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-start">
            <div className="min-w-0">
              <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                Uploaded document
              </p>
              <h3 className="mt-1 break-words text-lg font-semibold">
                {document.original_filename}
              </h3>
              <p className="mt-1 text-sm text-slate-600">
                {formatFileSize(document.file_size_bytes)} · {document.total_pages}{" "}
                {document.total_pages === 1 ? "page" : "pages"}
                {document.pdf_metadata.title &&
                  ` · ${document.pdf_metadata.title}`}
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <span className="inline-flex w-fit rounded-full bg-emerald-50 px-3 py-1 text-xs font-medium text-emerald-800">
                {document.processing_status === "completed"
                  ? "Extraction complete"
                  : "Complete with warnings"}
              </span>
              <button
                className="rounded-lg border border-rose-300 px-3 py-1.5 text-sm font-medium text-rose-800 hover:bg-rose-50 disabled:cursor-not-allowed disabled:opacity-50"
                type="button"
                disabled={isDeleting}
                onClick={() => {
                  setDeleteError(null);
                  setIsConfirmingDeletion(true);
                }}
              >
                Delete document
              </button>
            </div>
          </div>

          {isConfirmingDeletion && (
            <dialog
              ref={deleteDialogRef}
              aria-labelledby="delete-document-title"
              aria-describedby="delete-document-description"
              className="w-full max-w-2xl rounded-xl border border-rose-200 bg-rose-50 p-5 text-left shadow-xl backdrop:bg-slate-950/30"
              onCancel={(event) => {
                if (isDeleting) {
                  event.preventDefault();
                  return;
                }
                setDeleteError(null);
                setIsConfirmingDeletion(false);
              }}
            >
              <h4 id="delete-document-title" className="font-semibold text-rose-950">
                Delete this document?
              </h4>
              <p id="delete-document-description" className="mt-2 text-sm leading-6 text-rose-900">
                This permanently removes the original PDF, extracted text, OCR
                results, and associated files from local storage. This action
                cannot be undone from the application.
              </p>
              {deleteError && (
                <p className="mt-3 text-sm text-rose-800" role="alert">
                  Could not delete the document: {deleteError}
                </p>
              )}
              {isDeleting && (
                <p className="mt-3 text-sm text-rose-800" role="status" aria-live="polite">
                  Deleting document…
                </p>
              )}
              <div className="mt-4 flex flex-wrap justify-end gap-2">
                <button
                  className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-medium text-slate-700 disabled:opacity-50"
                  type="button"
                  disabled={isDeleting}
                  autoFocus
                  onClick={() => {
                    setDeleteError(null);
                    setIsConfirmingDeletion(false);
                  }}
                >
                  Cancel
                </button>
                <button
                  className="rounded-lg bg-rose-800 px-3 py-2 text-sm font-semibold text-white hover:bg-rose-900 disabled:cursor-not-allowed disabled:opacity-50"
                  type="button"
                  disabled={isDeleting}
                  onClick={() => void handleDeleteDocument()}
                >
                  {isDeleting ? "Deleting…" : "Delete permanently"}
                </button>
              </div>
            </dialog>
          )}

          <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
            <SummaryItem
              label="Source-text pages"
              value={document.page_summary.pages_with_text}
            />
            <SummaryItem
              label="OCR candidates"
              value={document.page_summary.pages_requiring_ocr}
            />
            <SummaryItem
              label="OCR complete"
              value={document.page_summary.pages_ocr_processed}
            />
            <SummaryItem
              label="Needs review"
              value={document.page_summary.pages_ocr_requiring_review}
            />
            <SummaryItem
              label="OCR failed"
              value={document.page_summary.pages_ocr_failed}
            />
            <SummaryItem
              label="OCR disabled"
              value={document.page_summary.pages_ocr_disabled}
            />
            <SummaryItem label="Page errors" value={document.page_summary.pages_with_errors} />
          </div>

          <div className="mt-6 grid gap-6 lg:grid-cols-[minmax(0,1fr)_16rem]">
            <section aria-labelledby="page-reader-title">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <h4 id="page-reader-title" className="font-semibold">
                  Original extracted text
                </h4>
                <nav className="flex items-center gap-2" aria-label="PDF page navigation">
                  <button
                    className="rounded-md border border-slate-300 px-3 py-1.5 text-sm disabled:opacity-40"
                    type="button"
                    disabled={currentPage <= 1 || isLoadingPage}
                    onClick={() => setCurrentPage((value) => Math.max(1, value - 1))}
                  >
                    Previous
                  </button>
                  <span className="min-w-20 text-center text-sm text-slate-600" aria-live="polite">
                    Page {currentPage} of {document.total_pages}
                  </span>
                  <button
                    className="rounded-md border border-slate-300 px-3 py-1.5 text-sm disabled:opacity-40"
                    type="button"
                    disabled={currentPage >= document.total_pages || isLoadingPage}
                    onClick={() =>
                      setCurrentPage((value) =>
                        Math.min(document.total_pages, value + 1),
                      )
                    }
                  >
                    Next
                  </button>
                </nav>
              </div>

              {pageError && (
                <p className="mt-4 text-sm text-rose-700" role="alert">
                  Could not load this page: {pageError}
                </p>
              )}
              {isLoadingPage && (
                <p className="mt-4 text-sm text-slate-600" role="status">
                  Loading page…
                </p>
              )}
              {page && (
                <div className="mt-4">
                  {page.status === "requires_ocr" && (
                    <p className="mb-3 rounded-lg bg-amber-50 px-4 py-3 text-sm text-amber-900" role="status">
                      No selectable source text was found. OCR output, when
                      available, is generated separately and should be checked
                      against the PDF.
                    </p>
                  )}
                  {page.status === "extraction_error" && (
                    <p className="mb-3 rounded-lg bg-rose-50 px-4 py-3 text-sm text-rose-800" role="alert">
                      Text extraction failed for this page.
                    </p>
                  )}
                  {page.warnings.map((warning) => (
                    <p
                      className="mb-3 text-sm text-amber-800"
                      key={`${warning.code}-${warning.page_number}`}
                    >
                      {warning.message}
                    </p>
                  ))}
                  {page.ocr_status === "completed" && (
                    <p className="mb-3 rounded-lg bg-emerald-50 px-4 py-3 text-sm text-emerald-900" role="status">
                      Tesseract OCR completed. Its mean word confidence is{" "}
                      {page.ocr_confidence?.toFixed(1)}% across{" "}
                      {page.ocr_word_count} words; verify the result against the
                      PDF.
                    </p>
                  )}
                  {page.ocr_status === "requires_review" && (
                    <p className="mb-3 rounded-lg bg-amber-50 px-4 py-3 text-sm text-amber-900" role="status">
                      OCR output needs review
                      {page.ocr_confidence !== null &&
                        ` (mean word confidence ${page.ocr_confidence.toFixed(1)}%)`}
                      . Do not treat recognized formulas or technical terms as
                      confirmed.
                    </p>
                  )}
                  {page.ocr_status === "failed" && (
                    <p className="mb-3 rounded-lg bg-rose-50 px-4 py-3 text-sm text-rose-800" role="alert">
                      OCR failed for this page. The original PDF is retained;
                      no OCR text was generated.
                    </p>
                  )}
                  {page.ocr_status === "disabled" && (
                    <p className="mb-3 rounded-lg bg-amber-50 px-4 py-3 text-sm text-amber-900" role="status">
                      OCR is disabled. The original PDF is retained, but no
                      machine-recognized text is available.
                    </p>
                  )}
                  <pre className="max-h-[34rem] min-h-48 overflow-auto whitespace-pre-wrap break-words rounded-xl border border-slate-200 bg-slate-50 p-4 font-sans text-sm leading-7 text-slate-800">
                    {page.extracted_text || "No text is available for this page."}
                  </pre>
                  <p className="mt-2 text-xs text-slate-500">
                    Source page {page.page_number}; extracted text is shown without
                    AI rewriting.
                  </p>
                  {page.ocr_text !== null && (
                    <section
                      className="mt-5"
                      aria-labelledby="ocr-output-title"
                    >
                      <h5 id="ocr-output-title" className="font-semibold">
                        OCR-generated text (not original source text)
                      </h5>
                      <pre className="mt-2 max-h-[34rem] overflow-auto whitespace-pre-wrap break-words rounded-xl border border-amber-200 bg-amber-50/50 p-4 font-sans text-sm leading-7 text-slate-800">
                        {page.ocr_text || "OCR did not recognize any text."}
                      </pre>
                      <p className="mt-2 text-xs text-slate-500">
                        {page.ocr_provider ?? "OCR"} output for source page{" "}
                        {page.page_number}. OCR can misread text, formulas, and
                        labels; compare it with the original PDF.
                      </p>
                    </section>
                  )}
                  {page.region_ocr_results.length > 0 && (
                    <section className="mt-5" aria-labelledby="region-ocr-title">
                      <h5 id="region-ocr-title" className="font-semibold">
                        Selected-region OCR (not original source text)
                      </h5>
                      <div className="mt-2 space-y-3">
                        {page.region_ocr_results.map((result) => (
                          <article
                            className="rounded-xl border border-amber-200 bg-amber-50/50 p-4"
                            key={result.region_id}
                          >
                            <p className="text-xs text-slate-600">
                              {result.provider} · OCR region{" "}
                              {result.status === "requires_review"
                                ? "needs review"
                                : "processed"}
                              {result.confidence !== null &&
                                ` · mean word confidence ${result.confidence.toFixed(1)}%`}
                            </p>
                            <pre className="mt-2 whitespace-pre-wrap break-words font-sans text-sm leading-7 text-slate-800">
                              {result.text || "OCR did not recognize text in this region."}
                            </pre>
                            {result.warnings.map((warning) => (
                              <p
                                className="mt-2 text-sm text-amber-800"
                                key={`${result.region_id}-${warning.code}`}
                              >
                                {warning.message}
                              </p>
                            ))}
                          </article>
                        ))}
                      </div>
                    </section>
                  )}
                  <SelectedRegionOCR
                    page={page}
                    onResult={(result) => {
                      setPage((current) =>
                        current
                          ? {
                              ...current,
                              region_ocr_results: [
                                ...current.region_ocr_results,
                                result,
                              ],
                            }
                          : current,
                      );
                    }}
                  />
                  <PageLayoutDetails layout={page.layout} />
                </div>
              )}
            </section>

            <aside className="border-t border-slate-200 pt-5 lg:border-l lg:border-t-0 lg:pl-5 lg:pt-0">
              <h4 className="font-semibold">Detected outline</h4>
              {outline && (
                <>
                  <p className="mt-1 text-xs leading-5 text-slate-500">
                    {outline.detection_method === "embedded_pdf_outline"
                      ? "Provided by the PDF outline."
                      : outline.detection_method === "typographic_heuristic"
                        ? "Heuristic based on text styling; not confirmed document structure."
                        : "No reliable headings detected."}
                  </p>
                  {outline.headings.length > 0 && (
                    <ul className="mt-3 max-h-80 space-y-1 overflow-auto">
                      {outline.headings.map((heading, index) => (
                        <li key={`${heading.page_number}-${heading.text}-${index}`}>
                          <button
                            className="w-full rounded-md px-2 py-1.5 text-left text-sm text-slate-700 hover:bg-emerald-50 hover:text-emerald-900"
                            type="button"
                            style={{
                              paddingLeft: `${Math.min(heading.level - 1, 6) * 0.75 + 0.5}rem`,
                            }}
                            onClick={() => setCurrentPage(heading.page_number)}
                          >
                            <span className="break-words">{heading.text}</span>
                            <span className="ml-2 whitespace-nowrap text-xs text-slate-500">
                              p. {heading.page_number}
                            </span>
                          </button>
                        </li>
                      ))}
                    </ul>
                  )}
                </>
              )}
              {outlineError && (
                <p className="mt-3 text-sm text-rose-700" role="alert">
                  Could not load the outline: {outlineError}
                </p>
              )}
            </aside>
          </div>
        </div>
      )}
    </section>
  );
}

function SummaryItem({ label, value }: { label: string; value: number }) {
  return (
    <div className="rounded-lg bg-slate-50 px-3 py-2.5">
      <p className="text-xs text-slate-500">{label}</p>
      <p className="mt-0.5 text-lg font-semibold">{value}</p>
    </div>
  );
}

export default DocumentWorkspace;
