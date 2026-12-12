import React, { useEffect, useRef, useState } from "react";
import {
  ArrowDown,
  ArrowUp,
  BookOpen,
  Download,
  FileText,
  FolderOpen,
  Image as Picture,
  Layers,
  Menu,
  Plus,
  Settings2,
  X,
} from "lucide-react";
import { IconButton, Modal, Select } from "../controls";
import { size, type PhotoCrop } from "../types";
import {
  convertPhoto,
  formats,
  inspect,
  zipOutputs,
  type ImageFormat,
  type Output,
  type PdfTool,
  type SourceFile,
} from "./convert";
import "./browser.css";

const PdfPreview = React.lazy(() => import("../PdfPreview"));
const repository = "https://github.com/thaeronconducto/MulThaeVerter";
const tools: Record<PdfTool, string> = {
  merge: "Merge PDFs",
  split: "Split by range",
  rotate: "Rotate pages",
  reorder: "Reorder pages",
};
type Result = Output & { id: string; url: string };

function exportPdf(files: File[], tool: PdfTool, range: string, angle: number) {
  return new Promise<Output>((resolve, reject) => {
    const worker = new Worker(new URL("./pdf.worker.ts", import.meta.url), {
      type: "module",
    });
    worker.onmessage = ({ data }) => {
      worker.terminate();
      data.error ? reject(Error(data.error)) : resolve(data.output);
    };
    worker.onerror = (e) => {
      worker.terminate();
      reject(Error(e.message || "PDF conversion failed."));
    };
    worker.postMessage({ files, tool, range, angle });
  });
}

function CropEditor({
  source,
  apply,
  close,
}: {
  source: SourceFile;
  apply: (value?: PhotoCrop) => void;
  close: () => void;
}) {
  const [crop, setCrop] = useState<PhotoCrop>(
    source.crop ?? { x: 0, y: 0, width: source.width, height: source.height },
  );
  const valid =
    crop.width > 0 &&
    crop.height > 0 &&
    crop.x >= 0 &&
    crop.y >= 0 &&
    crop.x + crop.width <= source.width &&
    crop.y + crop.height <= source.height;
  return (
    <Modal title="Crop image" close={close}>
      <div className="photo-stage">
        <div
          className="photo-surface"
          style={{ width: Math.round((320 * source.width) / source.height) }}
        >
          <img src={source.url} alt={source.file.name} />
          {valid && (
            <span
              className="photo-frame"
              style={{
                left: (crop.x / source.width) * 100 + "%",
                top: (crop.y / source.height) * 100 + "%",
                width: (crop.width / source.width) * 100 + "%",
                height: (crop.height / source.height) * 100 + "%",
              }}
            />
          )}
        </div>
      </div>
      <p className="hint">
        Original dimensions · {source.width} × {source.height} px
      </p>
      <div className="dimensions">
        {(["x", "y", "width", "height"] as const).map((key, i) => (
          <label className="field" key={key}>
            <span>{["Left", "Top", "Crop width", "Crop height"][i]} (px)</span>
            <input
              type="number"
              min={i < 2 ? 0 : 1}
              step="1"
              value={crop[key]}
              onChange={(e) =>
                setCrop({ ...crop, [key]: Math.trunc(Number(e.target.value)) })
              }
            />
          </label>
        ))}
      </div>
      {!valid && <p role="alert">Keep the crop inside the original image.</p>}
      <div className="browser-actions">
        <button className="secondary" onClick={() => apply()}>
          Full image
        </button>
        <button
          className="primary"
          disabled={!valid}
          onClick={() => apply(crop)}
        >
          Apply crop
        </button>
      </div>
    </Modal>
  );
}

export default function BrowserWorkspace() {
  const [tab, setTab] = useState<"images" | "pdf">("images");
  const [mobile, setMobile] = useState(false),
    [guide, setGuide] = useState(false);
  const [sources, setSources] = useState<SourceFile[]>([]),
    [results, setResults] = useState<Result[]>([]);
  const [view, setView] = useState<SourceFile | null>(null),
    [queueOnly, setQueueOnly] = useState(false);
  const [format, setFormat] = useState<ImageFormat>("png"),
    [quality, setQuality] = useState(90);
  const [width, setWidth] = useState(""),
    [height, setHeight] = useState("");
  const [tool, setTool] = useState<PdfTool>("merge"),
    [range, setRange] = useState(""),
    [angle, setAngle] = useState(90);
  const [busy, setBusy] = useState(""),
    [error, setError] = useState("");
  const input = useRef<HTMLInputElement>(null),
    urls = useRef(new Set<string>()),
    processing = useRef(false);
  const [encoders, setEncoders] = useState<ImageFormat[]>(["png", "jpeg"]);
  useEffect(() => {
    const canvas = document.createElement("canvas");
    canvas.width = canvas.height = 1;
    setEncoders(
      formats.filter((f) =>
        canvas.toDataURL("image/" + f).startsWith("data:image/" + f + ";"),
      ),
    );
    const owned = urls.current;
    return () => {
      for (const url of owned) URL.revokeObjectURL(url);
    };
  }, []);
  const chosen = sources.filter((s) => s.pages > 0 === (tab === "pdf"));
  function release(url: string) {
    urls.current.delete(url);
    URL.revokeObjectURL(url);
  }
  function removeSource(s: SourceFile) {
    setSources((all) => all.filter((x) => x.id !== s.id));
    release(s.url);
  }
  function removeResult(r: Result) {
    setResults((all) => all.filter((x) => x.id !== r.id));
    release(r.url);
  }
  function select(next: "images" | "pdf") {
    setTab(next);
    setQueueOnly(false);
    setMobile(false);
    setError("");
  }
  async function add(files: File[]) {
    if (processing.current || !files.length) return;
    processing.current = true;
    setError("");
    const errors = [];
    try {
      for (const [i, file] of files.entries()) {
        setBusy("Reading file " + (i + 1) + " of " + files.length);
        try {
          const s = await inspect(file, tab === "pdf");
          urls.current.add(s.url);
          setSources((all) => [...all, s]);
        } catch (e) {
          errors.push(file.name + " · " + (e as Error).message);
        }
      }
    } finally {
      setError(errors.join(" · "));
      setBusy("");
      processing.current = false;
      if (input.current) input.current.value = "";
    }
  }
  function move(s: SourceFile, offset: number) {
    const other = chosen[chosen.indexOf(s) + offset];
    if (other)
      setSources((all) =>
        all.map((x) => (x === s ? other : x === other ? s : x)),
      );
  }
  function finish(output: Output) {
    const url = URL.createObjectURL(output.blob);
    urls.current.add(url);
    setResults((all) => [...all, { ...output, url, id: crypto.randomUUID() }]);
  }
  async function run() {
    if (processing.current) return;
    processing.current = true;
    setError("");
    const errors = [];
    try {
      if (tab === "pdf" && tool === "merge") {
        setBusy("Merging documents");
        finish(
          await exportPdf(
            chosen.map((s) => s.file),
            tool,
            range,
            angle,
          ),
        );
      } else {
        for (const [i, source] of chosen.entries()) {
          setBusy("Converting " + (i + 1) + " of " + chosen.length);
          try {
            if (
              tab === "images" &&
              [width, height].some(
                (v) => v !== "" && (!Number.isInteger(+v) || +v < 1),
              )
            )
              throw Error("Enter positive whole-pixel dimensions.");
            finish(
              tab === "images"
                ? await convertPhoto(source, format, quality, +width, +height)
                : await exportPdf([source.file], tool, range, angle),
            );
          } catch (e) {
            errors.push(source.file.name + " · " + (e as Error).message);
          }
        }
      }
    } catch (e) {
      errors.push((e as Error).message);
    } finally {
      setError(errors.join(" · "));
      setBusy("");
      processing.current = false;
    }
  }
  const heading = queueOnly
    ? "Conversion Queue"
    : tab === "images"
      ? "Images"
      : "PDF Tools";
  return (
    <div className="app browser-workspace">
      <header className="mobile-head">
        <IconButton label="Open navigation" onClick={() => setMobile(true)}>
          <Menu />
        </IconButton>
        <b>MultThaeVerter</b>
      </header>
      {mobile && <div className="scrim" onClick={() => setMobile(false)} />}
      <aside className={"sidebar " + (mobile ? "open" : "")}>
        <div className="brand">
          <img src={import.meta.env.BASE_URL + "mark.svg"} alt="" />
          <span>
            Mult<span className="brand-mid">Thae</span>Verter
          </span>
        </div>
        <div className="nav-heading">WORKSPACE</div>
        <nav>
          <button
            className={
              "nav-item " + (!queueOnly && tab === "images" ? "active" : "")
            }
            disabled={!!busy}
            onClick={() => select("images")}
          >
            <Picture size={18} />
            Images
          </button>
          <button
            className={
              "nav-item " + (!queueOnly && tab === "pdf" ? "active" : "")
            }
            disabled={!!busy}
            onClick={() => select("pdf")}
          >
            <FileText size={18} />
            PDF Tools
          </button>
        </nav>
        <div className="nav-rule" />
        <div className="nav-utilities">
          <IconButton
            label="Conversion queue"
            onClick={() => {
              setQueueOnly(true);
              setMobile(false);
            }}
          >
            <Layers size={19} />
          </IconButton>
          <IconButton
            label="Format guide"
            onClick={() => {
              setGuide(true);
              setMobile(false);
            }}
          >
            <BookOpen size={19} />
          </IconButton>
        </div>
        <a className="local-card" href={repository}>
          <FolderOpen size={18} />
          <div>
            <b>Full local edition</b>
            <small>Source and setup on GitHub</small>
          </div>
        </a>
      </aside>
      <div className="main">
        <header className="topbar">
          <b>Browser workspace</b>
        </header>
        <main>
          <div className="page-heading">
            <div>
              <h1>{heading}</h1>
              <p>
                {queueOnly
                  ? "Download the results from this session."
                  : "Your files are processed on this device."}
              </p>
            </div>
          </div>
          {error && (
            <p className="alert" role="alert">
              {error}
            </p>
          )}
          {!queueOnly && (
            <div className="studio-grid">
              <section className="card source-card">
                <div className="card-heading">
                  <FolderOpen size={20} />
                  <h2>Add files</h2>
                </div>
                <div
                  className="dropzone"
                  onDragOver={(e) => e.preventDefault()}
                  onDrop={(e) => {
                    e.preventDefault();
                    void add([...e.dataTransfer.files]);
                  }}
                >
                  <h3>Drop your files here</h3>
                  <p>
                    {tab === "images"
                      ? "Static JPG, PNG and WebP"
                      : "PDF documents"}
                  </p>
                  <button
                    className="primary"
                    disabled={!!busy}
                    onClick={() => input.current?.click()}
                  >
                    <Plus size={16} />
                    Choose files
                  </button>
                  <input
                    ref={input}
                    aria-label="Choose source files"
                    type="file"
                    hidden
                    multiple
                    accept={tab === "images" ? ".jpg,.jpeg,.webp,.png" : ".pdf"}
                    onChange={(e) => void add([...(e.target.files ?? [])])}
                  />
                </div>
                {chosen.map((s, i) => (
                  <div className="draft-row" key={s.id}>
                    <div className="file-text">
                      <b>{s.file.name}</b>
                      <small>
                        {s.pages
                          ? s.pages + " pages"
                          : s.width + " × " + s.height + " px"}{" "}
                        · {size(s.file.size)}
                      </small>
                    </div>
                    <IconButton
                      label={(s.pages ? "Preview " : "Crop ") + s.file.name}
                      disabled={!!busy}
                      onClick={() => setView(s)}
                    >
                      {s.pages ? (
                        <FileText size={16} />
                      ) : (
                        <Settings2 size={16} />
                      )}
                    </IconButton>
                    {tab === "pdf" && tool === "merge" && (
                      <>
                        <IconButton
                          label={"Move earlier " + s.file.name}
                          disabled={!!busy || i === 0}
                          onClick={() => move(s, -1)}
                        >
                          <ArrowUp size={14} />
                        </IconButton>
                        <IconButton
                          label={"Move later " + s.file.name}
                          disabled={!!busy || i === chosen.length - 1}
                          onClick={() => move(s, 1)}
                        >
                          <ArrowDown size={14} />
                        </IconButton>
                      </>
                    )}
                    <IconButton
                      label={"Remove " + s.file.name}
                      disabled={!!busy}
                      onClick={() => removeSource(s)}
                    >
                      <X size={15} />
                    </IconButton>
                  </div>
                ))}
              </section>
              <section className="card source-card">
                <div className="card-heading">
                  <Settings2 size={20} />
                  <h2>Conversion settings</h2>
                </div>
                <fieldset disabled={!!busy}>
                  {tab === "images" ? (
                    <>
                      <Select
                        label="Output format"
                        value={format}
                        onChange={(v) => setFormat(v as ImageFormat)}
                      >
                        {encoders.map((f) => (
                          <option key={f} value={f}>
                            {f.toUpperCase()}
                          </option>
                        ))}
                      </Select>
                      {format !== "png" && (
                        <label className="field">
                          <span>Quality · {quality}%</span>
                          <input
                            type="range"
                            min="1"
                            max="100"
                            value={quality}
                            onChange={(e) => setQuality(+e.target.value)}
                          />
                        </label>
                      )}
                      <div className="dimensions">
                        <label className="field">
                          <span>Max width (px)</span>
                          <input
                            type="number"
                            min="1"
                            placeholder="Original"
                            value={width}
                            onChange={(e) => setWidth(e.target.value)}
                          />
                        </label>
                        <label className="field">
                          <span>Max height (px)</span>
                          <input
                            type="number"
                            min="1"
                            placeholder="Original"
                            value={height}
                            onChange={(e) => setHeight(e.target.value)}
                          />
                        </label>
                      </div>
                    </>
                  ) : (
                    <>
                      <Select
                        label="PDF operation"
                        value={tool}
                        onChange={(v) => {
                          setTool(v as PdfTool);
                          setRange("");
                        }}
                      >
                        {Object.entries(tools).map(([k, v]) => (
                          <option key={k} value={k}>
                            {v}
                          </option>
                        ))}
                      </Select>
                      {tool !== "merge" && (
                        <label className="field">
                          <span>
                            {tool === "reorder" ? "Page order" : "Page range"}
                          </span>
                          <input
                            placeholder={
                              tool === "split"
                                ? "1-3, 4-6"
                                : tool === "reorder"
                                  ? "3, 1, 2"
                                  : "All pages"
                            }
                            value={range}
                            onChange={(e) => setRange(e.target.value)}
                          />
                          <small>
                            {tool === "split"
                              ? "Separate groups with commas. Leave blank to split into single pages."
                              : tool === "reorder"
                                ? "Include every page once."
                                : ""}
                          </small>
                        </label>
                      )}
                      {tool === "rotate" && (
                        <Select
                          label="Rotation"
                          value={angle}
                          onChange={(v) => setAngle(+v)}
                        >
                          {[90, 180, 270].map((a) => (
                            <option key={a} value={a}>
                              {a}°
                            </option>
                          ))}
                        </Select>
                      )}
                    </>
                  )}
                </fieldset>
                <button
                  className="convert"
                  disabled={
                    !!busy ||
                    chosen.length < (tab === "pdf" && tool === "merge" ? 2 : 1)
                  }
                  onClick={run}
                >
                  Start conversion
                </button>
              </section>
            </div>
          )}
          {busy && (
            <p className="hint" role="status">
              {busy}
            </p>
          )}
          <section className="card queue-card">
            <div className="queue-header">
              <div className="card-heading">
                <Layers size={18} />
                <h2>Conversion queue</h2>
                <span className="count">{results.length}</span>
              </div>
              {results.length > 1 && (
                <button
                  className="secondary"
                  disabled={!!busy}
                  onClick={async () => {
                    setBusy("Preparing ZIP");
                    try {
                      const archive = await zipOutputs(
                        results,
                        "MultThaeVerter.zip",
                      );
                      const a = document.createElement("a");
                      a.href = URL.createObjectURL(archive.blob);
                      a.download = archive.name;
                      a.click();
                      setTimeout(() => URL.revokeObjectURL(a.href), 60000);
                    } catch (e) {
                      setError((e as Error).message);
                    } finally {
                      setBusy("");
                    }
                  }}
                >
                  Download ZIP
                </button>
              )}
            </div>
            {!results.length ? (
              <div className="empty-queue">
                Completed files will appear here.
              </div>
            ) : (
              results.map((r) => (
                <div className="job" key={r.id}>
                  <div className="job-line">
                    <div className="file-text">
                      <b>{r.name}</b>
                      <small>{size(r.blob.size)}</small>
                    </div>
                    <a
                      className="secondary"
                      href={r.url}
                      download={r.name}
                      aria-label={"Download " + r.name}
                    >
                      <Download size={15} />
                      Download
                    </a>
                    <IconButton
                      label={"Delete " + r.name}
                      onClick={() => removeResult(r)}
                    >
                      <X size={14} />
                    </IconButton>
                  </div>
                </div>
              ))
            )}
          </section>
          <footer>
            Download your results before closing or refreshing this tab.
          </footer>
        </main>
      </div>
      {guide && (
        <Modal title="Format guide" close={() => setGuide(false)}>
          <p className="hint">
            Convert, resize and crop JPG, PNG and WebP photos. Merge, split,
            rotate or reorder PDF pages.
          </p>
          <a className="secondary" href={repository}>
            Get RAW, YouTube, Office and advanced PDF tools
          </a>
        </Modal>
      )}
      {view &&
        (view.pages ? (
          <Modal title="PDF preview" close={() => setView(null)}>
            <React.Suspense fallback={<p>Loading preview…</p>}>
              <PdfPreview source={view} previewUrl={view.url} />
            </React.Suspense>
          </Modal>
        ) : (
          <CropEditor
            source={view}
            close={() => setView(null)}
            apply={(crop) => {
              setSources((all) =>
                all.map((s) => (s.id === view.id ? { ...s, crop } : s)),
              );
              setView(null);
            }}
          />
        ))}
    </div>
  );
}
