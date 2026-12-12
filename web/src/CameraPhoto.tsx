import { useEffect, useState } from "react";
import { Modal, Select } from "./controls";
import { api, type PhotoCrop, type Source } from "./types";

type Preview = { width: number; height: number; src: string };
const clamp = (value: number, low: number, high: number) =>
  Math.max(low, Math.min(value, high));

function frame(
  photo: Preview,
  width: number,
  height: number,
  cx: number,
  cy: number,
): PhotoCrop {
  return {
    x: clamp(Math.round(cx - width / 2), 0, photo.width - width),
    y: clamp(Math.round(cy - height / 2), 0, photo.height - height),
    width,
    height,
  };
}

export function CameraPhoto({
  source,
  initial,
  apply,
  close,
}: {
  source: Source;
  initial: PhotoCrop | null;
  apply: (crop: PhotoCrop | null) => void;
  close: () => void;
}) {
  const [photo, setPhoto] = useState<Preview | null>(null);
  const [error, setError] = useState("");
  const freeform = source.can_crop;
  const [crop, setCrop] = useState<PhotoCrop | null>(
    initial ??
      (freeform && source.width && source.height
        ? { x: 0, y: 0, width: source.width, height: source.height }
        : null),
  );
  useEffect(() => {
    const controller = new AbortController();
    api<Preview>("sources/" + source.id + "/photo-preview", {
      signal: controller.signal,
    })
      .then(setPhoto)
      .catch((e) => {
        if (!controller.signal.aborted) setError(e.message);
      });
    return () => controller.abort();
  }, [source.id]);
  const maxUnits = photo
    ? Math.floor(Math.min(photo.width / 4, photo.height / 5))
    : 0;
  const minUnits = Math.min(270, maxUnits);
  const valid =
    !crop ||
    (photo &&
      crop.x >= 0 &&
      crop.y >= 0 &&
      crop.width > 0 &&
      crop.height > 0 &&
      crop.x + crop.width <= photo.width &&
      crop.y + crop.height <= photo.height);

  function position(event: React.PointerEvent<HTMLDivElement>) {
    if (!photo || !crop || !valid) return;
    const box = event.currentTarget.getBoundingClientRect();
    setCrop(
      frame(
        photo,
        crop.width,
        crop.height,
        ((event.clientX - box.left) / box.width) * photo.width,
        ((event.clientY - box.top) / box.height) * photo.height,
      ),
    );
  }
  return (
    <Modal title={freeform ? "Crop image" : "Prepare for Canva"} close={close}>
      <p className="modal-filename">{source.name}</p>
      {error && <p role="alert">{error}</p>}
      {!error && !photo && (
        <p role="status">
          {freeform ? "Loading image…" : "Developing RAW preview…"}
        </p>
      )}
      {photo && (
        <>
          {!freeform && (
            <Select
              label="Photo framing"
              value={crop ? "crop" : "full"}
              onChange={(mode) =>
                setCrop(
                  mode === "full"
                    ? null
                    : frame(
                        photo,
                        4 * minUnits,
                        5 * minUnits,
                        photo.width / 2,
                        photo.height / 2,
                      ),
                )
              }
            >
              <option value="full">Full photo</option>
              <option value="crop" disabled={!maxUnits}>
                4:5 close-up
              </option>
            </Select>
          )}
          <div className="photo-stage">
            <div
              className={"photo-surface" + (crop ? " movable" : "")}
              style={{ width: Math.round((330 * photo.width) / photo.height) }}
              tabIndex={crop ? 0 : undefined}
              role="group"
              aria-label={
                crop
                  ? "Position the crop with the arrow keys"
                  : "Full photo preview"
              }
              onPointerDown={(e) => {
                if (crop) {
                  e.currentTarget.setPointerCapture(e.pointerId);
                  position(e);
                }
              }}
              onPointerMove={(e) => {
                if (e.currentTarget.hasPointerCapture(e.pointerId)) position(e);
              }}
              onKeyDown={(e) => {
                if (!crop || !valid) return;
                const arrows: Record<string, [number, number]> = {
                  ArrowLeft: [-1, 0],
                  ArrowRight: [1, 0],
                  ArrowUp: [0, -1],
                  ArrowDown: [0, 1],
                };
                const delta = arrows[e.key];
                if (!delta) return;
                e.preventDefault();
                const step = e.shiftKey
                  ? 1
                  : Math.max(1, Math.round(crop.width / 25));
                setCrop(
                  frame(
                    photo,
                    crop.width,
                    crop.height,
                    crop.x + crop.width / 2 + delta[0] * step,
                    crop.y + crop.height / 2 + delta[1] * step,
                  ),
                );
              }}
            >
              <img src={photo.src} alt={source.name} draggable={false} />
              {crop && valid && (
                <span
                  className="photo-frame"
                  style={{
                    left: (crop.x / photo.width) * 100 + "%",
                    top: (crop.y / photo.height) * 100 + "%",
                    width: (crop.width / photo.width) * 100 + "%",
                    height: (crop.height / photo.height) * 100 + "%",
                  }}
                />
              )}
            </div>
          </div>
          {freeform && crop && (
            <>
              <p className="hint">
                Original size {photo.width} × {photo.height} px. Set the crop
                size, then drag to position it.
              </p>
              <div className="crop-fields">
                {(["x", "y", "width", "height"] as const).map((key, index) => (
                  <label className="field" key={key}>
                    <span>
                      {["Left", "Top", "Crop width", "Crop height"][index]} (px)
                    </span>
                    <input
                      type="number"
                      min={index < 2 ? 0 : 1}
                      value={crop[key]}
                      onChange={(e) =>
                        setCrop({ ...crop, [key]: Math.trunc(+e.target.value) })
                      }
                    />
                  </label>
                ))}
              </div>
              {!valid && (
                <p role="alert">Keep the crop inside the original image.</p>
              )}
              <div className="crop-actions">
                <button className="secondary" onClick={() => apply(null)}>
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
            </>
          )}
          {!freeform && (
            <>
              {crop && (
                <>
                  <p className="hint">
                    Click or drag to center the frame on your subject.
                  </p>
                  {maxUnits > minUnits && (
                    <label className="field">
                      <span>Crop width</span>
                      <input
                        type="range"
                        min={minUnits}
                        max={maxUnits}
                        value={crop.width / 4}
                        aria-valuetext={crop.width + " pixels"}
                        onChange={(e) =>
                          setCrop(
                            frame(
                              photo,
                              4 * +e.target.value,
                              5 * +e.target.value,
                              crop.x + crop.width / 2,
                              crop.y + crop.height / 2,
                            ),
                          )
                        }
                      />
                    </label>
                  )}
                  {minUnits < 270 && (
                    <p className="hint">
                      This photo is smaller than a 1080 × 1350 post. The crop
                      keeps the available pixels.
                    </p>
                  )}
                </>
              )}
              <p className="photo-output" aria-live="polite">
                <strong>
                  {crop?.width ?? photo.width} × {crop?.height ?? photo.height}{" "}
                  px
                </strong>{" "}
                · sRGB PNG
              </p>
              <button
                className="primary modal-done"
                onClick={() => apply(crop)}
              >
                Use {crop ? "crop" : "full photo"}
              </button>
            </>
          )}
        </>
      )}
    </Modal>
  );
}
