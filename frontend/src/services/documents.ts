import type {
  DocumentMetadata,
  DocumentDeletionResult,
  DocumentOutline,
  NormalizedRegion,
  PageExtraction,
  RegionOCRResult,
} from "../types/documents";

const apiBaseUrl = import.meta.env.VITE_API_BASE_URL || "/api";

async function getErrorMessage(response: Response): Promise<string> {
  try {
    const body = (await response.json()) as { detail?: unknown };
    if (typeof body.detail === "string") {
      return body.detail;
    }
  } catch {
    // Use the HTTP status when the server does not return a JSON error.
  }
  return `Request failed (${response.status}).`;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${apiBaseUrl}${path}`, init);
  if (!response.ok) {
    throw new Error(await getErrorMessage(response));
  }
  return (await response.json()) as T;
}

export function uploadDocument(file: File): Promise<DocumentMetadata> {
  const body = new FormData();
  body.append("file", file);
  return request<DocumentMetadata>("/documents", {
    method: "POST",
    body,
  });
}

export function deleteDocument(
  documentId: string,
): Promise<DocumentDeletionResult> {
  return request<DocumentDeletionResult>(
    `/documents/${encodeURIComponent(documentId)}`,
    { method: "DELETE" },
  );
}

export function getDocumentPage(
  documentId: string,
  pageNumber: number,
): Promise<PageExtraction> {
  return request<PageExtraction>(
    `/documents/${encodeURIComponent(documentId)}/pages/${pageNumber}`,
  );
}

export function getDocumentOutline(
  documentId: string,
): Promise<DocumentOutline> {
  return request<DocumentOutline>(
    `/documents/${encodeURIComponent(documentId)}/outline`,
  );
}

export async function getDocumentPagePreview(
  documentId: string,
  pageNumber: number,
): Promise<string> {
  const response = await fetch(
    `${apiBaseUrl}/documents/${encodeURIComponent(documentId)}/pages/${pageNumber}/preview`,
  );
  if (!response.ok) {
    throw new Error(await getErrorMessage(response));
  }
  return URL.createObjectURL(await response.blob());
}

export function ocrDocumentPageRegion(
  documentId: string,
  pageNumber: number,
  region: NormalizedRegion,
): Promise<RegionOCRResult> {
  return request<RegionOCRResult>(
    `/documents/${encodeURIComponent(documentId)}/pages/${pageNumber}/ocr-regions`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ region }),
    },
  );
}
