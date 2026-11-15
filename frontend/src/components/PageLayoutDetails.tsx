import type { PageLayout } from "../types/documents";

interface PageLayoutDetailsProps {
  layout: PageLayout | null;
}

function PageLayoutDetails({ layout }: PageLayoutDetailsProps) {
  if (!layout) {
    return (
      <p className="mt-4 text-sm text-slate-600">
        Page layout metadata is unavailable.
      </p>
    );
  }

  return (
    <details className="mt-6 border-t border-slate-200 pt-4">
      <summary className="cursor-pointer text-sm font-semibold text-slate-800">
        Page layout analysis
      </summary>
      <div className="mt-3 space-y-4 text-sm text-slate-700">
        <p>
          {layout.page_width.toFixed(1)} × {layout.page_height.toFixed(1)} PDF
          points · reading order: {layout.reading_order_method.replace(/_/g, " ")}
          {layout.reading_order_confidence === "uncertain" &&
            " (review recommended)"}
        </p>

        <section>
          <h6 className="font-semibold">Text blocks in analyzed order</h6>
          {layout.text_blocks.length === 0 ? (
            <p className="mt-1 text-slate-600">No selectable text blocks.</p>
          ) : (
            <ol className="mt-2 max-h-64 space-y-2 overflow-auto">
              {layout.text_blocks.map((block) => (
                <li
                  className="rounded-md bg-slate-50 p-2"
                  key={block.block_index}
                >
                  <pre className="whitespace-pre-wrap break-words font-sans">
                    {block.text || "(empty block)"}
                  </pre>
                  <span className="mt-1 block text-xs text-slate-500">
                    Block {block.block_index + 1}
                    {block.column_index !== null &&
                      ` · column ${block.column_index + 1}`}
                    {" · "}
                    ({block.bbox.x0.toFixed(1)}, {block.bbox.y0.toFixed(1)})–
                    ({block.bbox.x1.toFixed(1)}, {block.bbox.y1.toFixed(1)})
                  </span>
                </li>
              ))}
            </ol>
          )}
        </section>

        <section>
          <h6 className="font-semibold">
            Detected tables ({layout.table_regions.length})
          </h6>
          {layout.table_regions.map((table, index) => (
            <p className="mt-1" key={`${table.bbox.x0}-${table.bbox.y0}-${index}`}>
              Heuristic region: {table.row_count} rows × {table.column_count}{" "}
              columns
              {table.caption ? ` · ${table.caption}` : ""}
            </p>
          ))}
          {layout.table_regions.length === 0 && (
            <p className="mt-1 text-slate-600">No table regions detected.</p>
          )}
        </section>

        <section>
          <h6 className="font-semibold">
            Embedded image regions ({layout.image_regions.length})
          </h6>
          {layout.image_regions.map((image) => (
            <p className="mt-1" key={image.region_id}>
              {image.region_id}: {image.pixel_width} × {image.pixel_height}px
              {image.candidate_for_review
                ? " · possible text-bearing region; review before OCR"
                : ""}
              {image.possible_duplicate_text
                ? " · may overlap selectable text"
                : ""}
              {image.caption ? ` · ${image.caption}` : ""}
            </p>
          ))}
          {layout.image_regions.length === 0 && (
            <p className="mt-1 text-slate-600">No embedded images detected.</p>
          )}
        </section>

        <p>
          Vector graphic candidates: {layout.vector_graphic_regions.length}.
          Region detection is heuristic; diagrams and tables are not
          reconstructed or interpreted.
        </p>
      </div>
    </details>
  );
}

export default PageLayoutDetails;
