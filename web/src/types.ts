import type { Tool } from "./PdfWorkbench";
export type Source = {
  id: string;
  name: string;
  ext: string;
  family: string;
  size: number | null;
  outputs: string[];
  locked?: boolean;
  duration?: number;
  pages?: number;
  width?: number;
  height?: number;
  frames?: number;
  can_crop?: boolean;
};
export type PhotoCrop = { x: number; y: number; width: number; height: number };
export type Options = {
  target: string;
  operation: string;
  bitrate: number;
  resolution: number;
  quality: number;
  width: number | null;
  height: number | null;
  aspect: boolean;
  crop: PhotoCrop | null;
  pages: string;
  angle: number;
};
export type Job = {
  id: string;
  state: string;
  stage: string;
  progress: number | null;
  size: number | null;
  note: string | null;
  error: string | null;
  result: string | null;
  sources: Source[];
  spec: Options & {
    estimate: number | null;
    estimate_range?: [number, number];
  };
};
export type Draft = {
  source: Source;
  selected: boolean;
  overrides: Partial<Options>;
};
export type Catalog = {
  raw_formats: string[];
  pdf_workbench: Record<string, Tool>;
  workflow_tools: string[];
  routes: Record<string, string[]>;
  youtube_outputs: string[];
  retention_hours: number;
  families: Record<string, string[]>;
  aliases: Record<string, string>;
  compressible: string[];
  tools: string[];
};
export const defaults: Options = {
  target: "",
  operation: "convert",
  bitrate: 192,
  resolution: 1080,
  quality: 80,
  width: null,
  height: null,
  aspect: true,
  crop: null,
  pages: "",
  angle: 90,
};
export function size(bytes?: number | null) {
  if (bytes == null) return "—";
  if (bytes < 1000) return bytes + " B";
  if (bytes < 1000000) return (bytes / 1000).toFixed(1) + " KB";
  return (bytes / 1000000).toFixed(2) + " MB";
}
export function settings(d: Draft, common: Options): Options {
  const opt = { ...common, ...d.overrides };
  if (opt.operation === "compress") opt.target = d.source.ext;
  else if (opt.operation !== "convert") opt.target = "pdf";
  else if (!d.source.outputs.includes(opt.target)) {
    const preferred: Record<string, string> = {
      Images: "png",
      Audio: "mp3",
      Video: "mp4",
      YouTube: "mp3",
      PDF: "docx",
      Documents: "pdf",
      Spreadsheets: "xlsx",
      Presentations: "pdf",
      "E-books": "epub",
    };
    opt.target = d.source.outputs.includes(preferred[d.source.family])
      ? preferred[d.source.family]
      : d.source.outputs[0];
  }
  if (opt.operation !== "convert" || (!d.source.can_crop && opt.target !== "png"))
    opt.crop = null;
  return opt;
}
export function estimate(s: Source, o: Options) {
  if (!s.duration) return null;
  if (o.target === "wav") return Math.round(s.duration * 48000 * 4 + 44);
  if (["mp3", "m4a"].includes(o.target))
    return Math.round(s.duration * o.bitrate * 125);
  return null;
}
export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch("/api/" + path, init);
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw Error(
      typeof data.detail === "string"
        ? data.detail
        : "The local engine could not complete this request.",
    );
  }
  return response.json();
}
export function post(body: unknown): RequestInit {
  return {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  };
}
