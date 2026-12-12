import React, { useEffect, useMemo, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  ArrowRight,
  AudioLines,
  BookOpen,
  Check,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  FileText,
  FolderOpen,
  HardDrive,
  Image as Picture,
  Layers,
  LayoutGrid,
  Link2,
  ListVideo,
  LoaderCircle,
  Menu,
  Music2,
  PanelTop,
  Plus,
  Settings2,
  ShieldCheck,
  SlidersHorizontal,
  Upload,
  X,
  Youtube,
  Minimize2,
  CircleAlert,
  Search,
} from "lucide-react";
import {
  api,
  post,
  defaults,
  estimate,
  settings,
  size,
  type Catalog,
  type Draft,
  type Job,
  type Options,
  type Source,
} from "./types";
import { IconButton, Select, Modal } from "./controls";
import { watchQueue } from "./queueStream";
import { ConversionQueue } from "./ConversionQueue";
import { CameraPhoto } from "./CameraPhoto";
import type { Params } from "./PdfWorkbench";
const PdfWorkbench = React.lazy(() => import("./PdfWorkbench"));
import "./style.css";
const PdfPreview = React.lazy(() => import("./PdfPreview"));
const workspaces = [
  { id: "all", label: "All Conversions", icon: LayoutGrid },
  { id: "youtube", label: "YouTube", icon: Youtube },
  { id: "media", label: "Audio & Video", icon: AudioLines },
  { id: "images", label: "Images", icon: Picture },
  { id: "documents", label: "Documents & E-books", icon: BookOpen },
  { id: "pdf", label: "PDF Tools", icon: FileText },
  { id: "compress", label: "Compression", icon: Minimize2 },
] as const;
type Space = (typeof workspaces)[number]["id"];
const pdfTools = [
  ["merge", "Merge PDFs"],
  ["split", "Split by range"],
  ["extract", "Extract pages"],
  ["reorder", "Reorder pages"],
  ["rotate", "Rotate pages"],
  ["delete", "Delete pages"],
  ["compress", "Compress PDF"],
  ["convert", "Export PDF"],
];
const subtitles: Record<Space, string> = {
  all: "Convert, compress, and organize your files in one place.",
  youtube:
    "Preview video links and playlists, then choose your download format.",
  media: "Convert audio and video, extract sound, and adjust output quality.",
  images: "Change formats, resize images, and develop camera RAW files.",
  documents: "Convert documents, workbooks, presentations, and e-books.",
  pdf: "Arrange, extract, and convert pages from your documents.",
  compress: "Reduce file size and compare the result with your original.",
};
const familiesFor: Partial<Record<Space, string[]>> = {
  media: ["Audio", "Video"],
  images: ["Images"],
  documents: ["Documents", "Spreadsheets", "Presentations", "E-books", "PDF"],
  pdf: ["PDF"],
};
function Art() {
  return (
    <div className="paper-art" aria-hidden="true">
      <span className="document sheet purple-sheet">
        <Music2 size={25} />
        <b>MP3</b>
      </span>
      <span className="document sheet coral-sheet">
        <FileText size={23} />
        <b>PDF</b>
      </span>
      <span className="document sheet lime-sheet">
        <Picture size={31} />
        <b>JPG</b>
      </span>
    </div>
  );
}
function App() {
  const [space, setSpace] = useState<Space>("all"),
    [mode, setMode] = useState<"files" | "links">("files");
  const [catalog, setCatalog] = useState<Catalog | null>(null),
    [jobs, setJobs] = useState<Job[]>([]),
    [worker, setWorker] = useState(false),
    [connected, setConnected] = useState(false);
  const [drafts, setDrafts] = useState<Draft[]>([]),
    [common, setCommon] = useState<Options>(defaults),
    [links, setLinks] = useState(""),
    [pending, setPending] = useState(""),
    [message, setMessage] = useState("");
  const [advanced, setAdvanced] = useState(false),
    [drag, setDrag] = useState(false),
    [guide, setGuide] = useState(false),
    [search, setSearch] = useState(""),
    [mobile, setMobile] = useState(false),
    [edit, setEdit] = useState<string | null>(null),
    [queueOnly, setQueueOnly] = useState(false);
  const [toolParams, setToolParams] = useState<Params>({});
  const [webUrl, setWebUrl] = useState("");
  const [photoId, setPhotoId] = useState<string | null>(null);
  const activeTool =
    space === "pdf" ? catalog?.pdf_workbench?.[common.operation] : undefined;
  const familyAllowed = (family: string) =>
    (space === "pdf" && common.operation === "merge" && family === "Images") ||
    !familiesFor[space] ||
    familiesFor[space]!.includes(family);
  const picker = useRef<HTMLInputElement>(null),
    queue = useRef<HTMLElement>(null);
  const visibleDrafts = useMemo(
    () =>
      drafts.filter(({ source }) => {
        if (space === "all") return true;
        if (space === "youtube") return source.ext === "youtube";
        if (space === "compress")
          return catalog?.compressible.includes(source.ext);
        return familyAllowed(source.family);
      }),
    [drafts, space, catalog, common.operation],
  );
  const selected = useMemo(
    () => visibleDrafts.filter((d) => d.selected),
    [visibleDrafts],
  );
  useEffect(() => {
    if (activeTool?.editor) setToolParams({});
  }, [activeTool?.editor, selected[0]?.source.id]);
  const effective = selected[0] ? settings(selected[0], common) : common;
  const refresh = () =>
    api<{ jobs: Job[]; worker: boolean }>("jobs").then((v) => {
      setJobs(v.jobs);
      setWorker(v.worker);
      setConnected(true);
    });
  useEffect(() => {
    let loaded = false, loading = false;
    const load = () => {
      if (loaded || loading) return;
      loading = true;
      api<Catalog>("catalog")
        .then(value => { loaded = true; setCatalog(value); })
        .catch(() => {})
        .finally(() => { loading = false; });
    };
    load();
    refresh().catch(() => {});
    return watchQueue((data) => {
      const snapshot = JSON.parse(data);
      setJobs(snapshot.jobs);
      setWorker(snapshot.worker);
      setConnected(true);
      load();
    }, () => setConnected(false));
  }, []);
  const change = (key: keyof Options, v: Options[keyof Options]) =>
    setCommon((o) => ({ ...o, [key]: v }));
  function navigate(s: Space) {
    setSpace(s);
    setToolParams({});
    setMode(s === "youtube" ? "links" : "files");
    setQueueOnly(false);
    setMobile(false);
    setMessage("");
    setAdvanced(false);
    setCommon({
      ...defaults,
      operation: s === "compress" ? "compress" : s === "pdf" ? "merge" : "convert",
    });
  }
  function openGuide() {
    setGuide(true);
    setSearch("");
    setMobile(false);
  }
  function addSources(srcs: Source[]) {
    setDrafts((old) => [
      ...old,
      ...srcs.map((source) => ({ source, selected: true, overrides: {} })),
    ]);
  }
  async function upload(files: FileList | File[]) {
    if (!files.length || pending) return;
    setMessage("");
    const failures: string[] = [];
    for (const [index, file] of Array.from(files).entries()) {
      setPending("Inspecting file " + (index + 1) + " of " + files.length);
      try {
        const body = new FormData();
        body.append("file", file);
        const s = await api<Source>("sources", { method: "POST", body });
        if (
          (space === "compress" && !catalog?.compressible.includes(s.ext)) ||
          !familyAllowed(s.family)
        ) {
          await api("sources/" + s.id, { method: "DELETE" });
          throw Error("Choose a compatible file for this workspace.");
        }
        addSources([s]);
      } catch (e) {
        failures.push(file.name + " — " + (e as Error).message);
      }
    }
    setMessage(failures.join(" · "));
    setPending("");
    if (picker.current) picker.current.value = "";
  }
  async function previewLinks() {
    if (pending) return;
    const errors: string[] = [];
    setMessage("");
    setPending("Looking up videos");
    for (const url of links.trim().split(/\s+/).filter(Boolean)) {
      try {
        addSources(await api<Source[]>("youtube", post({ url })));
      } catch (e) {
        errors.push((e as Error).message);
      }
    }
    if (!errors.length) setLinks("");
    setMessage(errors.join(" · "));
    setPending("");
  }
  async function importWebpage() {
    if (!webUrl.trim() || pending) return;
    setMessage("");
    setPending("Reading web page");
    try {
      addSources([await api<Source>("webpage", post({ url: webUrl.trim() }))]);
      setWebUrl("");
      change("target", "pdf");
    } catch (e) {
      setMessage((e as Error).message);
    } finally {
      setPending("");
    }
  }
  async function start() {
    if (!selected.length || pending) return;
    setMessage("");
    setPending("Adding to queue");
    try {
      if (activeTool?.editor && selected.length !== 1)
        throw Error("Select one PDF to apply its page edits.");
      const { password, ...params } = toolParams;
      const extra = activeTool
        ? {
            target: activeTool.target,
            params,
            password: typeof password === "string" ? password : undefined,
          }
        : {};
      const items =
        common.operation === "merge" || activeTool?.multiple
          ? [
              {
                ...common,
                target: "pdf",
                ...extra,
                sources: selected.map((d) => d.source.id),
              },
            ]
          : selected.map((d) => ({
              ...settings(d, common),
              ...extra,
              sources: [d.source.id],
            }));
      await api("jobs", post({ items }));
      if (password || activeTool?.editor) setToolParams({});
      setDrafts((ds) =>
        ds.filter(
          (d) => !selected.some((item) => item.source.id === d.source.id),
        ),
      );
      await refresh();
      queue.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
    } catch (e) {
      setMessage((e as Error).message);
    } finally {
      setPending("");
    }
  }
  function toggleDraft(id: string) {
    setDrafts((ds) =>
      ds.map((d) => (d.source.id === id ? { ...d, selected: !d.selected } : d)),
    );
  }
  function override(id: string, values: Partial<Options>) {
    setDrafts((ds) =>
      ds.map((d) =>
        d.source.id === id
          ? { ...d, overrides: { ...d.overrides, ...values } }
          : d,
      ),
    );
  }
  function move(i: number, n: number) {
    setDrafts((ds) => {
      const arr = [...ds],
        a = arr.indexOf(visibleDrafts[i]),
        b = arr.indexOf(visibleDrafts[n]);
      if (a >= 0 && b >= 0) [arr[a], arr[b]] = [arr[b], arr[a]];
      return arr;
    });
  }
  async function forget(id: string) {
    try {
      await api("sources/" + id, { method: "DELETE" });
      setDrafts((ds) => ds.filter((d) => d.source.id !== id));
      setEdit(null);
    } catch (e) {
      setMessage((e as Error).message);
    }
  }
  async function jobAction(id: string, action: string) {
    try {
      await api("jobs/" + id + (action === "delete" ? "" : "/" + action), {
        method: action === "delete" ? "DELETE" : "POST",
      });
      await refresh();
    } catch (e) {
      setMessage((e as Error).message);
    }
  }
  const inputExts = catalog
    ? Object.entries(catalog.families)
        .filter(([k]) => familyAllowed(k))
        .flatMap(([, v]) => v)
    : [];
  const allowed = selected.length
    ? selected[0].source.outputs.filter((format) =>
        selected.every((d) => d.source.outputs.includes(format)),
      )
    : mode === "links"
      ? (catalog?.youtube_outputs ?? [])
      : [...new Set(inputExts.flatMap((ext) => catalog?.routes[ext] ?? []))];
  const fileAccept = [
    ...inputExts,
    ...Object.entries(catalog?.aliases ?? {})
      .filter(([, v]) => inputExts.includes(v))
      .map(([k]) => k),
  ]
    .map((x) => "." + x)
    .join(",");
  const editing = drafts.find((d) => d.source.id === edit);
  const photoDraft = drafts.find((d) => d.source.id === photoId);
  const displaySettings = (
    o: Options,
    update: (k: keyof Options, v: Options[keyof Options]) => void,
    source?: Source,
  ) => {
    const media = ["mp3", "m4a", "wav", "mp4", "mov", "avi"].includes(o.target);
    const video = ["mp4", "mov", "avi"].includes(o.target);
    const image =
      source?.family === "Images" ||
      space === "images" ||
      [
        "jpg",
        "png",
        "webp",
        "gif",
        "heic",
        "avif",
        "tiff",
        "ico",
        "bmp",
      ].includes(o.target);
    return (
      <div className="advanced-fields">
        {media && o.target !== "wav" && (
          <Select
            label="Audio bitrate"
            value={o.bitrate}
            onChange={(v) => update("bitrate", +v)}
          >
            {[128, 192, 256, 320].map((x) => (
              <option key={x} value={x}>
                {x} kbps
              </option>
            ))}
          </Select>
        )}
        {o.target === "wav" && <small>PCM · 48 kHz · 16-bit stereo</small>}
        {video && (
          <Select
            label="Maximum resolution"
            value={o.resolution}
            onChange={(v) => update("resolution", +v)}
          >
            {[360, 480, 720, 1080, 2160].map((x) => (
              <option key={x} value={x}>
                {x === 2160 ? "4K (2160p)" : x + "p"}
              </option>
            ))}
          </Select>
        )}
        {(image || video || o.operation === "compress") && (
          <label className="field">
            <span>
              Quality <strong>{o.quality}%</strong>
            </span>
            <input
              type="range"
              min="1"
              max="100"
              value={o.quality}
              onChange={(e) => update("quality", +e.target.value)}
            />
          </label>
        )}
        {image && (
          <>
            <div className="dimensions">
              {(["width", "height"] as const).map((k) => (
                <label className="field" key={k}>
                  <span>{k === "width" ? "Width" : "Height"} (px)</span>
                  <input
                    type="number"
                    min="1"
                    max="16384"
                    value={o[k] ?? ""}
                    placeholder="Original"
                    onChange={(e) =>
                      update(k, e.target.value ? +e.target.value : null)
                    }
                  />
                </label>
              ))}
            </div>
            <label className="check">
              <input
                type="checkbox"
                checked={o.aspect}
                onChange={(e) => update("aspect", e.target.checked)}
              />{" "}
              Lock aspect ratio
            </label>
          </>
        )}
        {!media && !image && o.operation === "convert" && (
          <small>
            Available settings depend on the selected file and output.
          </small>
        )}
      </div>
    );
  };
  return (
    <div className="app">
      <header className="mobile-head">
        <IconButton label="Open navigation" onClick={() => setMobile(true)}>
          <Menu />
        </IconButton>
        <b>MultThaeVerter</b>
      </header>
      {mobile && <div className="scrim" onClick={() => setMobile(false)} />}
      <aside className={"sidebar " + (mobile ? "open" : "")}>
        <div className="brand">
          <img src="/mark.svg" alt="" />
          <span>
            Mult<span className="brand-mid">Thae</span>Verter
          </span>
        </div>
        <div className="nav-heading">WORKSPACE</div>
        <nav>
          {workspaces.map(({ id, label, icon: Icon }) => (
            <button
              key={id}
              className={
                space === id && !queueOnly ? "nav-item active" : "nav-item"
              }
              onClick={() => navigate(id)}
            >
              <Icon size={18} />
              <span>{label}</span>
              {space === id && !queueOnly && <i />}
            </button>
          ))}
        </nav>
        <div className="nav-rule" />
        <div className="nav-utilities">
          <IconButton label="Conversion queue" onClick={() => { setQueueOnly(true); setMobile(false); }}>
            <Layers size={19} />
          </IconButton>
          <IconButton label="Format guide" onClick={openGuide}><BookOpen size={19} /></IconButton>
        </div>
        <div className="local-card">
          <div className="local-icon">
            <HardDrive size={19} />
          </div>
          <div>
            <b>Local workspace</b>
            <small>On this device</small>
          </div>
        </div>
      </aside>
      <div className="main">
        <header className="topbar">
          <div>
            <PanelTop size={15} />
            <span>Workspace</span>
            <ChevronRight size={13} />
            <b>
              {queueOnly
                ? "Queue"
                : workspaces.find((x) => x.id === space)?.label}
            </b>
          </div>
          <button
            className="status"
            onClick={() => {
              refresh().catch(() =>
                setMessage(
                  "The API is offline. Start the local Docker Compose services.",
                ),
              );
              if (!worker)
                setMessage(
                  "The conversion worker is connecting. Check that the worker service is running.",
                );
            }}
            title="Refresh engine status"
          >
            <i className={connected && worker ? "online" : ""} />
            {connected
              ? worker
                ? "Engine online"
                : "Worker offline"
              : "Connecting"}
          </button>
        </header>
        <main>
          <div className="page-heading">
            <div>
              <div className="eyebrow">
                <span /> CONVERSION STUDIO
              </div>
              <h1>
                {queueOnly
                  ? "Conversion queue"
                  : space === "all"
                    ? "Converter workspace"
                    : workspaces.find((w) => w.id === space)?.label}
              </h1>
              <p>
                {queueOnly
                  ? "Track your conversions and download completed files."
                  : subtitles[space]}
              </p>
            </div>
            <div className="hero-glyph" aria-hidden="true">
              <i />
              <i />
              <i />
            </div>
          </div>
          {message && (
            <div className="alert" role="alert">
              <CircleAlert size={17} />
              <span>{message}</span>
              <IconButton
                label="Dismiss message"
                onClick={() => setMessage("")}
              >
                <X size={15} />
              </IconButton>
            </div>
          )}
          {!queueOnly && (
            <>
              {space === "pdf" && (
                <section className="pdf-toolbar">
                  <label>PDF operation</label>
                  <select
                    value={common.operation}
                    onChange={(e) => {
                      setCommon((o) => ({
                        ...o,
                        operation: e.target.value,
                        pages: "",
                      }));
                      setToolParams({});
                    }}
                  >
                    {pdfTools.map(([k, v]) => (
                      <option key={k} value={k}>
                        {v}
                      </option>
                    ))}
                    {Array.from(
                      new Set(
                        Object.values(catalog?.pdf_workbench ?? {}).map(
                          (t) => t.group,
                        ),
                      ),
                    ).map((group) => (
                      <optgroup key={group} label={group}>
                        {Object.entries(catalog!.pdf_workbench)
                          .filter(([, t]) => t.group === group)
                          .map(([key, t]) => (
                            <option key={key} value={key}>
                              {t.label}
                            </option>
                          ))}
                      </optgroup>
                    ))}
                  </select>
                </section>
              )}
              <div className="studio-grid">
                <section className="card source-card">
                  <div className="card-heading">
                    <div className="heading-icon">
                      <FolderOpen size={19} />
                    </div>
                    <h2>Add sources</h2>
                  </div>
                  {space === "all" && <div className="tabs" aria-label="Source type">
                    <button
                      className={mode === "files" ? "chosen" : ""}
                      onClick={() => setMode("files")}
                    >
                      <Upload size={15} />
                      File upload
                    </button>
                    <button
                      className={mode === "links" ? "chosen" : ""}
                      onClick={() => setMode("links")}
                    >
                      <Link2 size={15} />
                      YouTube links
                    </button>
                  </div>}
                  {mode === "files" ? (
                    <div
                      className={"dropzone " + (drag ? "dragging" : "")}
                      onDragOver={(e) => {
                        e.preventDefault();
                        setDrag(true);
                      }}
                      onDragLeave={() => setDrag(false)}
                      onDrop={(e) => {
                        e.preventDefault();
                        setDrag(false);
                        void upload(e.dataTransfer.files);
                      }}
                    >
                      <Art />
                      <h3>
                        {drag ? "Drop to add files" : "Drop your files here"}
                      </h3>
                      <p>or select files from your device</p>
                      <button
                        className="primary browse"
                        onClick={() => picker.current?.click()}
                        disabled={!!pending}
                      >
                        <Plus size={16} />
                        Choose files
                      </button>
                      <input
                        ref={picker}
                        type="file"
                        multiple
                        hidden
                        accept={fileAccept}
                        onChange={(e) =>
                          e.target.files && upload(e.target.files)
                        }
                      />
                    </div>
                  ) : (
                    <div className="linkbox">
                      <label htmlFor="video-links">
                        <Youtube size={18} />
                        Video or playlist links
                      </label>
                      <textarea
                        id="video-links"
                        placeholder="Paste YouTube links, one per line…"
                        value={links}
                        onChange={(e) => setLinks(e.target.value)}
                      />
                      <button
                        className="primary"
                        disabled={!links.trim() || !!pending}
                        onClick={previewLinks}
                      >
                        <ListVideo size={16} />
                        Preview videos
                      </button>
                    </div>
                  )}
                  <div className="source-foot">
                    <ShieldCheck size={14} />
                    <span>
                      {mode === "files"
                        ? "Files are processed on your device"
                        : "YouTube retrieval uses your internet connection"}
                    </span>
                  </div>
                  {pending && (
                    <div className="busy" role="status">
                      <LoaderCircle className="spinner" size={15} />
                      {pending}
                    </div>
                  )}
                  {space === "documents" && (
                    <details className="web-import">
                      <summary>Import a web page</summary>
                      <label className="field">
                        <span>Public web page URL</span>
                        <input
                          type="url"
                          placeholder="https://…"
                          value={webUrl}
                          onChange={(e) => setWebUrl(e.target.value)}
                        />
                      </label>
                      <small>
                        Imports page text and tables into the queue.
                      </small>
                      <button
                        className="secondary"
                        disabled={!webUrl.trim() || !!pending}
                        onClick={importWebpage}
                      >
                        Add web page
                      </button>
                    </details>
                  )}
                  {visibleDrafts.length > 0 && (
                    <div className="drafts">
                      <div className="draft-head">
                        <label className="check">
                          <input
                            type="checkbox"
                            checked={selected.length === visibleDrafts.length}
                            onChange={(e) =>
                              setDrafts((ds) =>
                                ds.map((d) =>
                                  visibleDrafts.includes(d)
                                    ? { ...d, selected: e.target.checked }
                                    : d,
                                ),
                              )
                            }
                          />
                          {selected.length} selected
                        </label>
                        <span>{visibleDrafts.length} sources</span>
                      </div>
                      {visibleDrafts.map((d, i) => {
                        const o = settings(d, common),
                          est = estimate(d.source, o);
                        return (
                          <div className="draft-row" key={d.source.id}>
                            <input
                              type="checkbox"
                              aria-label={"Select " + d.source.name}
                              checked={d.selected}
                              onChange={() => toggleDraft(d.source.id)}
                            />
                            <div className="file-text">
                              <b>{d.source.name}</b>
                              <small>
                                {d.source.ext.toUpperCase()} →{" "}
                                {(activeTool?.target ?? o.target).toUpperCase()}
                                {est ? " · ~" + size(est) : ""}
                                {o.crop && ` · ${o.crop.width} × ${o.crop.height} crop`}
                                {d.source.pages
                                  ? " · " + d.source.pages + " pages"
                                  : ""}
                              </small>
                              {common.operation === "convert" && (d.source.can_crop || catalog?.raw_formats.includes(d.source.ext)) && (
                                <button className="photo-action" onClick={() => setPhotoId(d.source.id)}>
                                  {d.source.can_crop ? "Crop image" : "Prepare for Canva"}
                                </button>
                              )}
                            </div>
                            {(common.operation === "merge" ||
                              activeTool?.multiple) && (
                              <>
                                <IconButton
                                  label="Move earlier"
                                  disabled={i === 0}
                                  onClick={() => move(i, i - 1)}
                                >
                                  <ChevronLeft size={16} />
                                </IconButton>
                                <IconButton
                                  label="Move later"
                                  disabled={i === visibleDrafts.length - 1}
                                  onClick={() => move(i, i + 1)}
                                >
                                  <ChevronRight size={16} />
                                </IconButton>
                              </>
                            )}
                            <IconButton
                              label={"Settings for " + d.source.name}
                              onClick={() => setEdit(d.source.id)}
                            >
                              <Settings2 size={16} />
                            </IconButton>
                            <IconButton
                              label={"Remove " + d.source.name}
                              onClick={() => forget(d.source.id)}
                            >
                              <X size={15} />
                            </IconButton>
                          </div>
                        );
                      })}
                    </div>
                  )}
                </section>
                <section className="card settings-card">
                  <div className="card-heading">
                    <div className="heading-icon">
                      <SlidersHorizontal size={18} />
                    </div>
                    <h2>Output settings</h2>
                  </div>
                  <div className="settings-body">
                    {activeTool && catalog ? (
                      <React.Suspense fallback={<p>Loading PDF tools…</p>}>
                        <PdfWorkbench
                          key={common.operation}
                          id={common.operation}
                          catalog={catalog}
                          source={selected[0]?.source}
                          params={toolParams}
                          change={setToolParams}
                        />
                      </React.Suspense>
                    ) : (
                      <>
                        {common.operation === "convert" ? (
                          <Select
                            label="Output format"
                            value={
                              allowed.includes(common.target)
                                ? common.target
                                : ""
                            }
                            onChange={(v) => change("target", v)}
                          >
                            <option value="">Auto-select format</option>
                            {allowed.map((x) => (
                              <option key={x} value={x}>
                                {x.toUpperCase()}
                              </option>
                            ))}
                          </Select>
                        ) : (
                          <div className="field">
                            <span>Output format</span>
                            <div className="readout">
                              {common.operation === "compress"
                                ? "Keep original format"
                                : "PDF document"}
                            </div>
                          </div>
                        )}
                        <Select
                          label="Quality preset"
                          value={
                            [55, 80, 95].includes(common.quality)
                              ? common.quality
                              : "custom"
                          }
                          onChange={(v) => {
                            const q = Number(v);
                            setCommon((o) => ({
                              ...o,
                              quality: q,
                              bitrate: q === 55 ? 128 : q === 95 ? 320 : 192,
                            }));
                          }}
                        >
                          <option value={55}>Smaller file</option>
                          <option value={80}>Balanced</option>
                          <option value={95}>High quality</option>
                          {![55, 80, 95].includes(common.quality) && (
                            <option value="custom">Custom</option>
                          )}
                        </Select>
                        {space === "pdf" &&
                          common.operation !== "merge" &&
                          common.operation !== "compress" && (
                            <label className="field">
                              <span>Page range or order</span>
                              <input
                                value={common.pages}
                                onChange={(e) =>
                                  change("pages", e.target.value)
                                }
                                placeholder="e.g. 1-3, 5"
                              />
                            </label>
                          )}
                        {common.operation === "rotate" && (
                          <Select
                            label="Rotation"
                            value={common.angle}
                            onChange={(v) => change("angle", +v)}
                          >
                            {[90, 180, 270].map((x) => (
                              <option key={x} value={x}>
                                {x}°
                              </option>
                            ))}
                          </Select>
                        )}
                        <button
                          className="advanced-toggle"
                          onClick={() => setAdvanced(!advanced)}
                          aria-expanded={advanced}
                        >
                          <Settings2 size={15} />
                          Advanced settings
                          <ChevronDown
                            size={15}
                            className={advanced ? "flipped" : ""}
                          />
                        </button>
                        {advanced &&
                          displaySettings(
                            effective,
                            change,
                            selected[0]?.source,
                          )}
                      </>
                    )}
                  </div>
                  <button
                    className="convert"
                    disabled={
                      !selected.length ||
                      !!pending ||
                      !worker ||
                      (activeTool?.editor &&
                        (!toolParams.marks?.length || selected.length !== 1)) ||
                      (activeTool?.workflow && !toolParams.steps?.length)
                    }
                    onClick={start}
                  >
                    Start conversion
                    {selected.length > 1 ? " (" + selected.length + ")" : ""}
                    <ArrowRight size={16} />
                  </button>
                </section>
              </div>

            </>
          )}
          <ConversionQueue jobs={jobs} jobAction={jobAction} queue={queue} />
          <footer>
            <HardDrive size={13} /> Results are kept locally for{" "}
            {catalog?.retention_hours ?? 24} hours.
          </footer>
        </main>
      </div>
      {guide && (
        <Modal title="Format guide" close={() => setGuide(false)}>
          <label className="guide-search">
            <Search size={16} />
            <input
              autoFocus
              placeholder="Find a format or category"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </label>
          {catalog ? (
            Object.entries(catalog.families)
              .filter(([k, formats]) =>
                (k + " " + formats.join(" "))
                  .toLowerCase()
                  .includes(search.toLowerCase()),
              )
              .map(([k, formats]) => (
                <div className="guide-row" key={k}>
                  <b>{k}</b>
                  <p>{formats.map((x) => x.toUpperCase()).join(" · ")}</p>
                </div>
              ))
          ) : (
            <p>Connect the local engine to load the format guide.</p>
          )}
          <small>
            Output options are shown after the source is inspected. Camera RAW,
            SVG, and PSD are import formats.
          </small>
        </Modal>
      )}
      {photoDraft && (
        <CameraPhoto key={photoDraft.source.id} source={photoDraft.source}
          initial={settings(photoDraft, common).crop} close={() => setPhotoId(null)}
          apply={crop => {
            override(photoDraft.source.id, photoDraft.source.can_crop
              ? { crop }
              : { target: "png", width: null, height: null, aspect: true, crop });
            setPhotoId(null);
          }} />
      )}
      {editing && (
        <Modal title="Source settings" close={() => setEdit(null)}>
          <p className="modal-filename">{editing.source.name}</p>
          {common.operation === "convert" && (
            <Select
              label="Output format"
              value={settings(editing, common).target}
              onChange={(v) => override(editing.source.id, { target: v })}
            >
              {editing.source.outputs.map((x) => (
                <option key={x} value={x}>
                  {x.toUpperCase()}
                </option>
              ))}
            </Select>
          )}
          {displaySettings(
            settings(editing, common),
            (k, v) => override(editing.source.id, { [k]: v }),
            editing.source,
          )}
          {(editing.source.frames ?? 0) > 1 && (
            <p className="hint">
              Animated input. Still-image outputs extract the first frame.
            </p>
          )}
          {editing.source.locked && (
            <p className="hint">
              This PDF is protected. Use Unlock with password to create an
              unlocked copy.
            </p>
          )}
          {editing.source.ext === "pdf" && !editing.source.locked && (
            <>
              <label className="field">
                <span>Pages</span>
                <input
                  value={settings(editing, common).pages}
                  onChange={(e) =>
                    override(editing.source.id, { pages: e.target.value })
                  }
                  placeholder="All pages"
                />
              </label>
              {settings(editing, common).target === "docx" && (
                <p className="hint">
                  Exports editable text. Complex layouts are approximate.
                </p>
              )}
              <React.Suspense fallback={<p>Loading preview…</p>}>
                <PdfPreview source={editing.source} />
              </React.Suspense>
            </>
          )}
          <button className="primary modal-done" onClick={() => setEdit(null)}>
            <Check size={16} />
            Done
          </button>
        </Modal>
      )}
    </div>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
