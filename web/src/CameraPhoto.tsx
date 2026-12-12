import { useEffect, useState } from "react";
import { Modal, Select } from "./controls";
import { api, type PhotoCrop, type Source } from "./types";

type Preview = { width: number; height: number; src: string };
const clamp = (value: number, low: number, high: number) =>
  Math.max(low, Math.min(value, high));

function frame(photo: Preview, units: number, cx: number, cy: number): PhotoCrop {
  const width = 4 * units, height = 5 * units;
  return {
    x: clamp(Math.round(cx - width / 2), 0, photo.width - width),
    y: clamp(Math.round(cy - height / 2), 0, photo.height - height),
    width, height,
  };
}

export function CameraPhoto({ source, initial, apply, close }: {
  source: Source; initial: PhotoCrop | null;
  apply: (crop: PhotoCrop | null) => void; close: () => void;
}) {
  const [photo, setPhoto] = useState<Preview | null>(null);
  const [error, setError] = useState("");
  const [crop, setCrop] = useState<PhotoCrop | null>(initial);
  useEffect(() => {
    const controller = new AbortController();
    api<Preview>("sources/" + source.id + "/photo-preview", { signal: controller.signal })
      .then(setPhoto)
      .catch((e) => { if (!controller.signal.aborted) setError(e.message); });
    return () => controller.abort();
  }, [source.id]);
  const maxUnits = photo ? Math.floor(Math.min(photo.width / 4, photo.height / 5)) : 0;
  const minUnits = Math.min(270, maxUnits);

  function position(event: React.PointerEvent<HTMLDivElement>) {
    if (!photo || !crop) return;
    const box = event.currentTarget.getBoundingClientRect();
    setCrop(frame(photo, crop.width / 4, (event.clientX - box.left) / box.width * photo.width,
      (event.clientY - box.top) / box.height * photo.height));
  }
  return (
    <Modal title="Prepare for Canva" close={close}>
      <p className="modal-filename">{source.name}</p>
      {error && <p role="alert">{error}</p>}
      {!error && !photo && <p role="status">Developing RAW preview…</p>}
      {photo && <>
        <Select label="Photo framing" value={crop ? "crop" : "full"} onChange={(mode) =>
          setCrop(mode === "full" ? null : frame(photo, minUnits, photo.width / 2, photo.height / 2))}>
          <option value="full">Full photo</option>
          <option value="crop" disabled={!maxUnits}>4:5 close-up</option>
        </Select>
        <div className="photo-stage">
          <div className={"photo-surface" + (crop ? " movable" : "")}
            style={{ width: Math.round(330 * photo.width / photo.height) }}
            tabIndex={crop ? 0 : undefined} role="group"
            aria-label={crop ? "Position the crop with the arrow keys" : "Full photo preview"}
            onPointerDown={e => { if (crop) { e.currentTarget.setPointerCapture(e.pointerId); position(e); } }}
            onPointerMove={e => { if (e.currentTarget.hasPointerCapture(e.pointerId)) position(e); }}
            onKeyDown={e => {
              if (!crop) return;
              const arrows: Record<string, [number, number]> = {
                ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1],
              };
              const delta = arrows[e.key];
              if (!delta) return;
              e.preventDefault();
              const step = e.shiftKey ? 1 : Math.max(1, Math.round(crop.width / 25));
              setCrop(frame(photo, crop.width / 4, crop.x + crop.width / 2 + delta[0] * step,
                crop.y + crop.height / 2 + delta[1] * step));
            }}>
            <img src={photo.src} alt="Developed camera photo" draggable={false} />
            {crop && <span className="photo-frame" style={{
              left: (crop.x / photo.width * 100) + "%", top: (crop.y / photo.height * 100) + "%",
              width: (crop.width / photo.width * 100) + "%", height: (crop.height / photo.height * 100) + "%",
            }} />}
          </div>
        </div>
        {crop && <>
          <p className="hint">Click or drag to center the frame on your subject.</p>
          {maxUnits > minUnits && <label className="field"><span>Crop width</span>
            <input type="range" min={minUnits} max={maxUnits} value={crop.width / 4}
              aria-valuetext={crop.width + " pixels"} onChange={e => setCrop(frame(photo, +e.target.value,
                crop.x + crop.width / 2, crop.y + crop.height / 2))} /></label>}
          {minUnits < 270 && <p className="hint">This photo is smaller than a 1080 × 1350 post. The crop keeps the available pixels.</p>}
        </>}
        <p className="photo-output" aria-live="polite"><strong>{crop?.width ?? photo.width} × {crop?.height ?? photo.height} px</strong> · sRGB PNG</p>
        <button className="primary modal-done" onClick={() => apply(crop)}>Use {crop ? "crop" : "full photo"}</button>
      </>}
    </Modal>
  );
}
