import type { PhotoCrop } from "../types";

export type ImageFormat = "png" | "jpeg" | "webp";
export type PdfTool = "merge" | "split" | "rotate" | "reorder";
export type SourceFile = {
  id: string;
  file: File;
  url: string;
  width: number;
  height: number;
  pages: number;
  crop?: PhotoCrop;
};
export type Output = { name: string; blob: Blob };
export const formats: ImageFormat[] = ["png", "jpeg", "webp"];

export function fileStem(name: string) {
  return name.replace(/\.[^.]+$/, "").replace(/[\\/]/g, "_") || "converted";
}

export async function inspect(file: File, pdf: boolean): Promise<SourceFile> {
  const source = {
    id: crypto.randomUUID(),
    file,
    width: 0,
    height: 0,
    pages: 0,
    url: "",
  };
  if (pdf) {
    const { PDFDocument } = await import("pdf-lib");
    const doc = await PDFDocument.load(await file.arrayBuffer());
    source.pages = doc.getPageCount();
    if (!source.pages) throw Error("This PDF has no pages.");
  } else {
    const data = new DataView(await file.arrayBuffer());
    const word = (p: number) => data.getUint32(p);
    const png = data.byteLength >= 12 && word(0) === 0x89504e47;
    const webp =
      data.byteLength >= 12 && word(0) === 0x52494646 && word(8) === 0x57454250;
    const jpeg = data.byteLength >= 2 && data.getUint16(0) === 0xffd8;
    if (!png && !webp && !jpeg) throw Error("Choose a JPG, PNG or WebP photo.");
    // Animation control chunks precede the first displayed frame.
    if (png || webp) {
      for (let pos = png ? 8 : 12; pos + 8 <= data.byteLength; ) {
        const type = word(pos + (png ? 4 : 0));
        if (type === 0x6163544c || type === 0x414e494d)
          throw Error("Use the full local edition for animated images.");
        if (type === 0x49444154 || type === 0x56503820 || type === 0x5650384c)
          break;
        const length = data.getUint32(pos + (png ? 0 : 4), webp);
        pos += png ? length + 12 : length + (length % 2) + 8;
      }
    }
    const image = await createImageBitmap(file, {
      imageOrientation: "from-image",
    });
    source.width = image.width;
    source.height = image.height;
    image.close();
  }
  source.url = URL.createObjectURL(file);
  return source;
}

export async function convertPhoto(
  source: SourceFile,
  format: ImageFormat,
  quality: number,
  width: number,
  height: number,
): Promise<Output> {
  const image = await createImageBitmap(source.file, {
    imageOrientation: "from-image",
  });
  try {
    const crop = source.crop ?? {
      x: 0,
      y: 0,
      width: image.width,
      height: image.height,
    };
    if (
      crop.x < 0 ||
      crop.y < 0 ||
      crop.width < 1 ||
      crop.height < 1 ||
      crop.x + crop.width > image.width ||
      crop.y + crop.height > image.height
    )
      throw Error("The crop must fit inside the original image.");
    const ratio =
      width || height
        ? Math.min(
            width ? width / crop.width : Infinity,
            height ? height / crop.height : Infinity,
          )
        : 1;
    const w = Math.max(1, Math.round(crop.width * ratio)),
      h = Math.max(1, Math.round(crop.height * ratio));
    if (w * h > 64_000_000 || Math.max(w, h) > 16384)
      throw Error("Choose smaller dimensions or use the local edition.");
    const canvas = document.createElement("canvas");
    canvas.width = w;
    canvas.height = h;
    try {
      const ctx = canvas.getContext("2d");
      if (!ctx) throw Error("This browser could not create a canvas.");
      if (format === "jpeg") {
        ctx.fillStyle = "#fff";
        ctx.fillRect(0, 0, w, h);
      }
      ctx.imageSmoothingQuality = "high";
      ctx.drawImage(image, crop.x, crop.y, crop.width, crop.height, 0, 0, w, h);
      const mime = "image/" + format;
      const blob = await new Promise<Blob>((resolve, reject) =>
        canvas.toBlob(
          (value) => {
            if (value?.type === mime) resolve(value);
            else
              reject(
                Error(
                  "This browser cannot write that image format. Choose another format.",
                ),
              );
          },
          mime,
          quality / 100,
        ),
      );
      return {
        name:
          fileStem(source.file.name) +
          "-converted." +
          (format === "jpeg" ? "jpg" : format),
        blob,
      };
    } finally {
      canvas.width = canvas.height = 0;
    }
  } finally {
    image.close();
  }
}

export async function zipOutputs(
  files: Output[],
  name: string,
): Promise<Output> {
  const { zip } = await import("fflate");
  const entries: Record<string, Uint8Array> = Object.create(null);
  const used = new Set<string>();
  for (const file of files) {
    let entry = file.name,
      n = 2;
    const stem = fileStem(file.name),
      extension = file.name.slice(stem.length);
    while (used.has(entry.toLowerCase()))
      entry = stem + " (" + n++ + ")" + extension;
    used.add(entry.toLowerCase());
    entries[entry] = new Uint8Array(await file.blob.arrayBuffer());
  }
  const bytes = await new Promise<Uint8Array>((resolve, reject) =>
    zip(entries, { level: 0 }, (err, result) =>
      err ? reject(err) : resolve(result),
    ),
  );
  return {
    name,
    blob: new Blob([new Uint8Array(bytes)], { type: "application/zip" }),
  };
}
