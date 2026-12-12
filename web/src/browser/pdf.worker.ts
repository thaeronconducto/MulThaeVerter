import { PDFDocument, degrees } from "pdf-lib";
import { fileStem, zipOutputs, type PdfTool, type Output } from "./convert";

function groups(text: string, count: number): number[][] {
  if (!text.trim()) return Array.from({ length: count }, (_, i) => [i]);
  return text.split(",").map((part) => {
    const match = /^\s*(\d+)\s*(?:-\s*(\d+))?\s*$/.exec(part);
    if (!match) throw Error("Enter page numbers or ranges, such as 1-3, 5.");
    const a = Number(match[1]),
      b = Number(match[2] ?? a);
    if (Math.min(a, b) < 1 || Math.max(a, b) > count)
      throw Error("A page number is outside the document.");
    return Array.from(
      { length: Math.abs(a - b) + 1 },
      (_, i) => a - 1 + i * Math.sign(b - a),
    );
  });
}

self.onmessage = async ({
  data,
}: MessageEvent<{
  files: File[];
  tool: PdfTool;
  range: string;
  angle: number;
}>) => {
  try {
    const { files, tool, range, angle } = data;
    const docs = [];
    for (const file of files)
      docs.push(await PDFDocument.load(await file.arrayBuffer()));
    const first = docs[0],
      name = fileStem(files[0].name);
    const count = first.getPageCount();
    async function save(doc: PDFDocument, suffix: string): Promise<Output> {
      const raw = await doc.save();
      return {
        name: name + "-" + suffix + ".pdf",
        blob: new Blob([new Uint8Array(raw)], { type: "application/pdf" }),
      };
    }
    let output: Output;
    if (tool === "merge") {
      const merged = await PDFDocument.create();
      for (const doc of docs)
        for (const page of await merged.copyPages(doc, doc.getPageIndices()))
          merged.addPage(page);
      output = await save(merged, "merged");
    } else if (tool === "rotate") {
      for (const i of new Set(groups(range, count).flat())) {
        const page = first.getPage(i);
        page.setRotation(degrees((page.getRotation().angle + angle) % 360));
      }
      output = await save(first, "rotated");
    } else {
      const selection = groups(range, count);
      const ordered = selection.flat();
      if (
        tool === "reorder" &&
        (!range.trim() ||
          ordered.length !== count ||
          new Set(ordered).size !== count)
      )
        throw Error("Enter every page exactly once in the desired order.");
      const outputs = [];
      for (const pages of tool === "split" ? selection : [ordered]) {
        const doc = await PDFDocument.create();
        for (const page of await doc.copyPages(first, pages)) doc.addPage(page);
        outputs.push(
          await save(
            doc,
            tool === "split" ? "part-" + (outputs.length + 1) : "reordered",
          ),
        );
      }
      output =
        outputs.length === 1
          ? outputs[0]
          : await zipOutputs(outputs, name + "-split.zip");
    }
    self.postMessage({ output });
  } catch (e) {
    self.postMessage({ error: (e as Error).message });
  }
};
