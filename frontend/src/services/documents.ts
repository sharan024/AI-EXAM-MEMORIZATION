import type {
  DocumentMetadata,
  DocumentOutline,
  PageExtraction,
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
