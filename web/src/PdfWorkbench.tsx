import { useRef, useState } from "react";
import {
  ChevronDown,
  ChevronUp,
  Plus,
  Trash2,
  Pencil,
  Save,
} from "lucide-react";
import { IconButton, Modal, Select } from "./controls";
import PdfPreview from "./PdfPreview";
import type { Catalog, Source } from "./types";

export type Region = [number, number, number, number];
export type Mark = {
  page: number;
  rect: Region;
  kind: string;
  text: string;
  size: number;
  image?: string;
};
type Primitive = string | number;
export type Field = {
  key: string;
  label: string;
  default: Primitive;
  options: string[] | null;
  kind: string;
};
export type Tool = {
  label: string;
  group: string;
  target: string;
  fields: Field[];
  editor?: boolean;
  multiple?: boolean;
  workflow?: boolean;
  help?: string;
};
export type Step = { tool: string; params: Params };
export type Params = {
  [key: string]: Primitive | Mark[] | Step[] | undefined;
  marks?: Mark[];
  steps?: Step[];
};
const actions: Record<string, string> = {
  text: "Add text",
  replace: "Replace existing text",
  rectangle: "Rectangle",
  ellipse: "Ellipse",
  link: "Web link",
  highlight: "Highlight",
  strikeout: "Strike through",
  note: "Sticky note",
  image: "Insert image",
  signature: "Typed signature",
  drawn: "Draw signature",
  field: "Create text field",
  checkbox: "Create checkbox",
  fill: "Fill existing text field",
  check: "Set checkbox",
  redact: "Erase selected area",
};
const palettes: Record<string, string[]> = {
  edit: [
    "text",
    "replace",
    "link",
    "image",
    "rectangle",
    "ellipse",
    "highlight",
    "strikeout",
    "note",
  ],
  "fill-sign": ["fill", "check", "signature", "drawn", "image", "text"],
  "create-form": ["field", "checkbox"],
  redact: ["redact"],
};
async function readImage(file: File) {
  return new Promise<string>((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(Error("Image could not be read."));
    reader.onload = () => resolve(String(reader.result));
    reader.readAsDataURL(file);
  });
}
function Fields({
  tool,
  params,
  onChange,
}: {
  tool: Tool;
  params: Params;
  onChange: (p: Params) => void;
}) {
  return (
    <>
      {tool.fields.map((f) => {
        const value = String(params[f.key] ?? f.default);
        const update = (v: Primitive) => onChange({ ...params, [f.key]: v });
        if (f.options)
          return (
            <Select key={f.key} label={f.label} value={value} onChange={update}>
              {f.options.map((op) => (
                <option key={op}>{op}</option>
              ))}
            </Select>
          );
        if (f.kind === "textarea")
          return (
            <label className="field" key={f.key}>
              <span>{f.label}</span>
              <textarea
                value={value}
                onChange={(e) => update(e.target.value)}
              />
            </label>
          );
        if (f.kind === "image")
          return (
            <label className="field" key={f.key}>
              <span>{f.label}</span>
              <input
                type="file"
                accept="image/png,image/jpeg"
                onChange={async (e) => {
                  const file = e.target.files?.[0];
                  update(file ? await readImage(file) : "");
                }}
              />
            </label>
          );
        return (
          <label className="field" key={f.key}>
            <span>{f.label}</span>
            <input
              type={["number", "decimal"].includes(f.kind) ? "number" : f.kind}
              step={f.kind === "decimal" ? "any" : undefined}
              autoComplete={f.kind === "password" ? "new-password" : undefined}
              value={value}
              onChange={(e) => update(e.target.value)}
            />
          </label>
        );
      })}
    </>
  );
}
function SignaturePad({ save }: { save: (data: string) => void }) {
  const canvas = useRef<HTMLCanvasElement>(null),
    drawing = useRef(false);
  function point(e: React.PointerEvent<HTMLCanvasElement>) {
    const node = e.currentTarget,
      r = node.getBoundingClientRect();
    return {
      x: ((e.clientX - r.left) * node.width) / r.width,
      y: ((e.clientY - r.top) * node.height) / r.height,
    };
  }
  return (
    <div className="signature-pad">
      <span>Draw your signature</span>
      <canvas
        ref={canvas}
        width={720}
        height={160}
        aria-label="Draw signature"
        onPointerDown={(e) => {
          const node = e.currentTarget,
            ctx = node.getContext("2d")!,
            p = point(e);
          node.setPointerCapture(e.pointerId);
          drawing.current = true;
          ctx.strokeStyle = "#16251a";
          ctx.lineWidth = 3;
          ctx.lineCap = "round";
          ctx.beginPath();
          ctx.moveTo(p.x, p.y);
        }}
        onPointerMove={(e) => {
          if (drawing.current) {
            const p = point(e),
              ctx = e.currentTarget.getContext("2d")!;
            ctx.lineTo(p.x, p.y);
            ctx.stroke();
          }
        }}
        onPointerUp={(e) => {
          drawing.current = false;
          save(e.currentTarget.toDataURL("image/png"));
        }}
        onPointerCancel={() => {
          drawing.current = false;
        }}
      />
      <button
        className="secondary"
        onClick={() => {
          canvas.current?.getContext("2d")?.clearRect(0, 0, 720, 160);
          save("");
        }}
      >
        Clear signature
      </button>
    </div>
  );
}
function RegionEditor({
  id,
  source,
  marks,
  save,
  close,
}: {
  id: string;
  source: Source;
  marks: Mark[];
  save: (marks: Mark[]) => void;
  close: () => void;
}) {
  const [kind, setKind] = useState(palettes[id][0]),
    [text, setText] = useState(""),
    [size, setSize] = useState(14),
    [image, setImage] = useState("");
  const [selected, setSelected] = useState<{
      page: number;
      rect: Region;
    } | null>(null),
    [list, setList] = useState(marks);
  const needsText = [
    "text",
    "replace",
    "signature",
    "field",
    "checkbox",
    "fill",
    "link",
    "note",
  ].includes(kind);
  const canPlace =
    selected &&
    (!needsText || text.trim() || kind === "fill") &&
    (!["image", "drawn"].includes(kind) || image);
  function place() {
    if (!selected || !canPlace) return;
    setList([
      ...list,
      {
        ...selected,
        kind: kind === "drawn" ? "image" : kind,
        text: kind === "check" ? (text === "Off" ? "Off" : "On") : text,
        size,
        image: ["image", "drawn"].includes(kind) ? image : undefined,
      },
    ]);
    setSelected(null);
  }
  return (
    <Modal
      title={
        id === "redact"
          ? "Redact PDF"
          : id === "create-form"
            ? "Create PDF form"
            : "Edit PDF"
      }
      close={close}
    >
      <div className="pdf-edit">
        <Select
          label="Edit"
          value={kind}
          onChange={(v) => {
            setKind(v);
            setImage("");
            setText("");
          }}
        >
          {palettes[id].map((k) => (
            <option value={k} key={k}>
              {actions[k]}
            </option>
          ))}
        </Select>
        {needsText && (
          <label className="field">
            <span>
              {kind === "link"
                ? "Destination URL"
                : kind === "checkbox" || kind === "field"
                  ? "Field name"
                  : "Text"}
            </span>
            <input value={text} onChange={(e) => setText(e.target.value)} />
          </label>
        )}
        {["text", "replace", "signature"].includes(kind) && (
          <label className="field">
            <span>Font size (pt)</span>
            <input
              type="number"
              min="4"
              max="144"
              value={size}
              onChange={(e) => setSize(+e.target.value)}
            />
          </label>
        )}
        {kind === "check" && (
          <Select
            label="Checkbox value"
            value={text === "Off" ? "Off" : "On"}
            onChange={setText}
          >
            <option>On</option>
            <option>Off</option>
          </Select>
        )}
        {kind === "drawn" && <SignaturePad save={setImage} />}
        {kind === "image" && (
          <label className="field">
            <span>Image or signature file</span>
            <input
              type="file"
              accept="image/png,image/jpeg"
              onChange={async (e) => {
                const f = e.target.files?.[0];
                setImage(f ? await readImage(f) : "");
              }}
            />
          </label>
        )}
        <p className="hint">Drag a box on the page, then choose Add edit.</p>
        <PdfPreview
          source={source}
          onRegion={(page, rect) => setSelected({ page, rect })}
          marks={list}
          selection={selected}
        />
        <button className="secondary" disabled={!canPlace} onClick={place}>
          <Plus size={14} />
          Add edit
        </button>
        {list.map((m, i) => (
          <div className="pdf-step" key={i}>
            <span>
              {actions[m.kind]} · page {m.page}
            </span>
            <IconButton
              label="Remove edit"
              onClick={() => setList(list.filter((_, n) => n !== i))}
            >
              <Trash2 size={14} />
            </IconButton>
          </div>
        ))}
        <button
          className="primary"
          disabled={!!selected}
          onClick={() => {
            save(list);
            close();
          }}
        >
          Apply {list.length} {list.length === 1 ? "edit" : "edits"}
        </button>
      </div>
    </Modal>
  );
}
const workflowKey = "multthaeverter.pdf.workflows.v1";
function workflows(): Record<string, Step[]> {
  try {
    return JSON.parse(localStorage.getItem(workflowKey) || "{}");
  } catch {
    return {};
  }
}
function WorkflowEditor({
  catalog,
  steps,
  update,
}: {
  catalog: Catalog;
  steps: Step[];
  update: (s: Step[]) => void;
}) {
  const [choice, setChoice] = useState("grayscale"),
    [saved, setSaved] = useState(workflows),
    [name, setName] = useState(""),
    [notice, setNotice] = useState("");
  const tools = catalog.pdf_workbench;
  function move(i: number, d: number) {
    const next = [...steps];
    [next[i], next[i + d]] = [next[i + d], next[i]];
    update(next);
  }
  return (
    <div className="workflow">
      <Select
        label="Load saved workflow"
        value=""
        onChange={(v) => {
          if (saved[v]) {
            update(saved[v]);
            setName(v);
          }
        }}
      >
        <option value="">Choose a workflow</option>
        {Object.keys(saved).map((k) => (
          <option key={k}>{k}</option>
        ))}
      </Select>
      {steps.map((s, i) => (
        <div className="workflow-step" key={i}>
          <div className="pdf-step">
            <b>
              {i + 1}. {tools[s.tool].label}
            </b>
            <IconButton
              label="Move step up"
              disabled={!i}
              onClick={() => move(i, -1)}
            >
              <ChevronUp size={14} />
            </IconButton>
            <IconButton
              label="Move step down"
              disabled={i === steps.length - 1}
              onClick={() => move(i, 1)}
            >
              <ChevronDown size={14} />
            </IconButton>
            <IconButton
              label="Remove step"
              onClick={() => update(steps.filter((_, n) => n !== i))}
            >
              <Trash2 size={14} />
            </IconButton>
          </div>
          <Fields
            tool={tools[s.tool]}
            params={s.params}
            onChange={(p) =>
              update(steps.map((v, n) => (n === i ? { ...v, params: p } : v)))
            }
          />
        </div>
      ))}
      <Select label="Next tool" value={choice} onChange={setChoice}>
        {catalog.workflow_tools.map((k) => (
          <option value={k} key={k}>
            {tools[k].label}
          </option>
        ))}
      </Select>
      <button
        className="secondary"
        onClick={() => update([...steps, { tool: choice, params: {} }])}
      >
        <Plus size={14} />
        Add step
      </button>
      <label className="field">
        <span>Workflow name</span>
        <input value={name} onChange={(e) => setName(e.target.value)} />
      </label>
      <button
        className="secondary"
        disabled={!name.trim() || !steps.length}
        onClick={() => {
          const n = { ...saved, [name.trim()]: steps };
          try {
            localStorage.setItem(workflowKey, JSON.stringify(n));
            setSaved(n);
            setNotice("Saved on this device.");
          } catch {
            setNotice("Device storage is full.");
          }
        }}
      >
        <Save size={14} />
        Save workflow
      </button>
      {notice && <small>{notice}</small>}
    </div>
  );
}
export default function PdfWorkbench({
  id,
  catalog,
  source,
  params,
  change,
}: {
  id: string;
  catalog: Catalog;
  source?: Source;
  params: Params;
  change: (p: Params) => void;
}) {
  const [open, setOpen] = useState(false);
  const tool = catalog.pdf_workbench[id];
  return (
    <div className="pdf-settings">
      <p className="tool-title">{tool.label}</p>
      {tool.help && <p className="hint">{tool.help}</p>}
      <Fields tool={tool} params={params} onChange={change} />
      {tool.editor && (
        <>
          <button
            className="secondary"
            disabled={!source || source.locked}
            onClick={() => setOpen(true)}
          >
            <Pencil size={14} />
            {params.marks?.length
              ? "Review edits (" + params.marks.length + ")"
              : "Open page editor"}
          </button>
          {open && source && (
            <RegionEditor
              id={id}
              source={source}
              marks={params.marks ?? []}
              save={(marks) => change({ ...params, marks })}
              close={() => setOpen(false)}
            />
          )}
        </>
      )}
      {tool.workflow && (
        <WorkflowEditor
          catalog={catalog}
          steps={params.steps ?? []}
          update={(steps) => change({ ...params, steps })}
        />
      )}
    </div>
  );
}
