import {
  useEffect,
  useRef,
  useState,
  type PointerEvent,
} from "react";

import {
  getDocumentPagePreview,
  ocrDocumentPageRegion,
} from "../services/documents";
import type {
  NormalizedRegion,
  PageExtraction,
  RegionOCRResult,
} from "../types/documents";

interface SelectedRegionOCRProps {
  page: PageExtraction;
  onResult: (result: RegionOCRResult) => void;
}

interface Point {
  x: number;
  y: number;
}

function getErrorMessage(error: unknown): string {
  return error instanceof Error ? error.message : "The request could not be completed.";
}

function clamp(value: number): number {
  return Math.min(1, Math.max(0, value));
}

function SelectedRegionOCR({ page, onResult }: SelectedRegionOCRProps) {
  const imageRef = useRef<HTMLImageElement>(null);
  const startPoint = useRef<Point | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [selection, setSelection] = useState<NormalizedRegion | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [isDragging, setIsDragging] = useState(false);
  const [isProcessing, setIsProcessing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    let objectUrl: string | null = null;
    setPreviewUrl(null);
    setSelection(null);
    setError(null);
    setIsLoading(true);

    getDocumentPagePreview(page.document_id, page.page_number)
      .then((url) => {
        objectUrl = url;
        if (active) {
          setPreviewUrl(url);
        } else {
          URL.revokeObjectURL(url);
        }
      })
      .catch((previewError: unknown) => {
        if (active) {
          setError(getErrorMessage(previewError));
        }
      })
      .finally(() => {
        if (active) {
          setIsLoading(false);
        }
      });

    return () => {
      active = false;
      if (objectUrl) {
        URL.revokeObjectURL(objectUrl);
      }
    };
  }, [page.document_id, page.page_number]);

  function getPoint(event: PointerEvent<HTMLImageElement>): Point {
    const bounds = event.currentTarget.getBoundingClientRect();
    return {
      x: clamp((event.clientX - bounds.left) / bounds.width),
      y: clamp((event.clientY - bounds.top) / bounds.height),
    };
  }

  function handlePointerDown(event: PointerEvent<HTMLImageElement>) {
    if (event.button !== 0) {
      return;
    }
    event.preventDefault();
    const point = getPoint(event);
    startPoint.current = point;
    setSelection({ x0: point.x, y0: point.y, x1: point.x, y1: point.y });
    setIsDragging(true);
    event.currentTarget.setPointerCapture(event.pointerId);
  }

  function handlePointerMove(event: PointerEvent<HTMLImageElement>) {
    if (!isDragging || !startPoint.current) {
      return;
    }
    const current = getPoint(event);
    setSelection({
      x0: Math.min(startPoint.current.x, current.x),
      y0: Math.min(startPoint.current.y, current.y),
      x1: Math.max(startPoint.current.x, current.x),
      y1: Math.max(startPoint.current.y, current.y),
    });
  }

  function handlePointerUp(event: PointerEvent<HTMLImageElement>) {
    if (!isDragging || !startPoint.current) {
      return;
    }
    handlePointerMove(event);
    setIsDragging(false);
    startPoint.current = null;
    if (event.currentTarget.hasPointerCapture(event.pointerId)) {
      event.currentTarget.releasePointerCapture(event.pointerId);
    }
  }

  async function handleOCR() {
    if (!selection || isProcessing) {
      return;
    }
    setError(null);
    setIsProcessing(true);
    try {
      const result = await ocrDocumentPageRegion(
        page.document_id,
        page.page_number,
        selection,
      );
      onResult(result);
      setSelection(null);
    } catch (requestError: unknown) {
      setError(getErrorMessage(requestError));
    } finally {
      setIsProcessing(false);
    }
  }

  return (
    <section className="mt-6 border-t border-slate-200 pt-5">
      <h5 className="font-semibold">OCR a selected page region</h5>
      <p className="mt-1 text-sm leading-6 text-slate-600">
        Drag over text in the page preview. Only the selected area is sent to
        OCR; its result remains separate from the original extracted text.
      </p>
      {isLoading && (
        <p className="mt-3 text-sm text-slate-600" role="status">
          Loading page preview…
        </p>
      )}
      {previewUrl && (
        <div className="relative mt-3 overflow-hidden rounded-lg border border-slate-300 bg-slate-100">
          <img
            ref={imageRef}
            className="block h-auto w-full touch-none cursor-crosshair select-none"
            src={previewUrl}
            alt={`Page ${page.page_number} preview; drag to select an OCR region`}
            draggable={false}
            onPointerDown={handlePointerDown}
            onPointerMove={handlePointerMove}
            onPointerUp={handlePointerUp}
            onPointerCancel={handlePointerUp}
          />
          {selection && (
            <div
              className="pointer-events-none absolute border-2 border-emerald-700 bg-emerald-300/20"
              style={{
                left: `${selection.x0 * 100}%`,
                top: `${selection.y0 * 100}%`,
                width: `${(selection.x1 - selection.x0) * 100}%`,
                height: `${(selection.y1 - selection.y0) * 100}%`,
              }}
            />
          )}
        </div>
      )}
      {error && (
        <p className="mt-3 text-sm text-rose-700" role="alert">
          {error}
        </p>
      )}
      <button
        className="mt-3 rounded-lg border border-emerald-800 px-3 py-2 text-sm font-semibold text-emerald-900 disabled:cursor-not-allowed disabled:opacity-50"
        type="button"
        disabled={
          !selection ||
          selection.x1 - selection.x0 < 0.01 ||
          selection.y1 - selection.y0 < 0.01 ||
          isProcessing
        }
        onClick={handleOCR}
      >
        {isProcessing ? "Processing selected region…" : "OCR selected region"}
      </button>
    </section>
  );
}

export default SelectedRegionOCR;
