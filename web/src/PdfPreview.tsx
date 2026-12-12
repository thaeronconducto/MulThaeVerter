import { useEffect, useRef, useState } from "react";
import { ChevronLeft, ChevronRight } from "lucide-react";
import type { Mark, Region } from "./PdfWorkbench";
import type { Source } from "./types";
import workerUrl from "pdfjs-dist/build/pdf.worker.min.mjs?url";
export default function PdfPreview({
  source,
  previewUrl,
  onRegion,
  marks = [],
  selection,
}: {
  source: Pick<Source, "id" | "pages">;
  previewUrl?: string;
  onRegion?: (page: number, rect: Region) => void;
  marks?: Mark[];
  selection?: { page: number; rect: Region } | null;
}) {
  const start = useRef<number[] | null>(null);
  const [drag, setDrag] = useState<Region | null>(null);
  function point(e: React.PointerEvent<HTMLDivElement>) {
    const box = e.currentTarget.getBoundingClientRect();
    return [
      Math.max(0, Math.min(1, (e.clientX - box.left) / box.width)),
      Math.max(0, Math.min(1, (e.clientY - box.top) / box.height)),
    ];
  }
  function region(e: React.PointerEvent<HTMLDivElement>): Region {
    const [x, y] = point(e),
      [a, b] = start.current!;
    return [Math.min(a, x), Math.min(b, y), Math.max(a, x), Math.max(b, y)];
  }
  const [page, setPage] = useState(1),
    [error, setError] = useState("");
  const canvas = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    let cancelled = false;
    let cleanup = () => {};
    import("pdfjs-dist")
      .then(async (pdf) => {
        if (cancelled) return;
        pdf.GlobalWorkerOptions.workerSrc = workerUrl;
        const task = pdf.getDocument({ url: previewUrl ?? "/api/sources/" + source.id + "/preview", isEvalSupported: false });
        cleanup = () => {
          void task.destroy();
        };
        const doc = await task.promise;
        const pg = await doc.getPage(page);
        if (cancelled || !canvas.current) return;
        const node = canvas.current,
          vp = pg.getViewport({ scale: 1 });
        const view = pg.getViewport({ scale: Math.min(1.5, 520 / vp.width) });
        node.width = view.width;
        node.height = view.height;
        await pg.render({
          canvasContext: node.getContext("2d")!,
          viewport: view,
        }).promise;
      })
      .catch((e) => {
        if (!cancelled) setError(String(e));
      });
    return () => {
      cancelled = true;
      cleanup();
    };
  }, [source.id, previewUrl, page]);
  return (
    <div className="pdf-preview">
      {error ? (
        <p>{error}</p>
      ) : (
        <div
          className={"pdf-sheet " + (onRegion ? "pick" : "")}
          onPointerDown={(e) => {
            if (!onRegion) return;
            e.currentTarget.setPointerCapture(e.pointerId);
            start.current = point(e);
          }}
          onPointerMove={(e) => {
            if (start.current) setDrag(region(e));
          }}
          onPointerCancel={() => {
            start.current = null;
            setDrag(null);
          }}
          onPointerUp={(e) => {
            if (start.current && onRegion) {
              const r = region(e);
              if (r[2] - r[0] > 0.002 && r[3] - r[1] > 0.002) onRegion(page, r);
            }
            start.current = null;
            setDrag(null);
          }}
        >
          <canvas ref={canvas} aria-label={"Page " + page} />
          {[
            ...marks.filter((m) => m.page === page),
            ...(selection?.page === page
              ? [{ rect: selection.rect, kind: "selection" }]
              : []),
            ...(drag ? [{ rect: drag, kind: "selection" }] : []),
          ].map((m, i) => (
            <i
              key={i}
              className={"pdf-region " + m.kind}
              style={{
                left: m.rect[0] * 100 + "%",
                top: m.rect[1] * 100 + "%",
                width: (m.rect[2] - m.rect[0]) * 100 + "%",
                height: (m.rect[3] - m.rect[1]) * 100 + "%",
              }}
            />
          ))}
        </div>
      )}
      <div className="pager">
        <button
          disabled={page <= 1}
          onClick={() => setPage(page - 1)}
          aria-label="Previous page"
        >
          <ChevronLeft size={16} />
        </button>{" "}
        Page {page} of {source.pages}{" "}
        <button
          disabled={page === (source.pages ?? 1)}
          onClick={() => setPage(page + 1)}
          aria-label="Next page"
        >
          <ChevronRight size={16} />
        </button>
      </div>
    </div>
  );
}
