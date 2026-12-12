import type { Ref } from "react";
import {
  Download,
  FileAudio2,
  FileImage,
  FileText,
  Inbox,
  Layers,
  RefreshCw,
  Trash2,
  Video,
  X,
  Youtube,
} from "lucide-react";
import { IconButton } from "./controls";
import { size, type Job } from "./types";

const icons: Record<string, typeof FileText> = {
  Images: FileImage,
  Audio: FileAudio2,
  YouTube: Youtube,
  Video,
};
export function ConversionQueue({
  jobs,
  jobAction,
  queue,
}: {
  jobs: Job[];
  jobAction: (id: string, action: string) => void;
  queue: Ref<HTMLElement>;
}) {
  const done = jobs.some((job) => job.state === "completed");
  return (
    <section className="card queue-card" ref={queue}>
      <div className="queue-header">
        <div className="card-heading">
          <div className="heading-icon">
            <Layers size={19} />
          </div>
          <h2>Conversion queue</h2>
          <span className="count">{jobs.length}</span>
        </div>
        {done ? (
          <a className="secondary" href="/api/downloads.zip">
            <Download size={14} />
            Download ZIP
          </a>
        ) : (
          <button className="secondary" disabled>
            <Download size={14} />
            Download ZIP
          </button>
        )}
      </div>
      {!jobs.length ? (
        <div className="empty-queue">
          <span>
            <Inbox size={25} />
          </span>
          <div>
            <b>Your queue is empty</b>
            <p>Add a source and start a conversion to see its progress here.</p>
          </div>
        </div>
      ) : (
        jobs.map((j) => {
          const s = j.sources[0],
            Icon = icons[s.family] ?? FileText;
          return (
            <div className="job" key={j.id}>
              <div className="job-line">
                <span className="file-icon">
                  <Icon size={19} />
                </span>
                <div className="file-text">
                  <b>
                    {s.name}
                    {j.sources.length > 1 ? " + " + (j.sources.length - 1) : ""}
                  </b>
                  <small>
                    {j.spec.operation === "convert"
                      ? ""
                      : j.spec.operation + " · "}
                    {s.ext.toUpperCase()} →{" "}
                    {j.result?.split(".").pop()?.toUpperCase() ||
                      j.spec.target.toUpperCase()}{" "}
                    {j.size != null ? (
                      " · " + size(j.size)
                    ) : j.spec.estimate_range && j.state === "running" ? (
                      <span title="Estimated from the video encoded so far">
                        {" · ~" + j.spec.estimate_range.map(size).join(" – ")}
                      </span>
                    ) : j.spec.estimate ? (
                      " · ~" + size(j.spec.estimate)
                    ) : (
                      ""
                    )}
                  </small>
                </div>
                <span className={"stage " + j.state}>
                  {j.stage}
                  {j.state === "running" && j.progress != null
                    ? " " + Math.floor(j.progress) + "%"
                    : ""}
                </span>
                <div className="job-actions">
                  {j.state === "completed" && (
                    <a
                      className="icon-btn"
                      aria-label={"Download " + s.name}
                      href={"/api/jobs/" + j.id + "/download"}
                    >
                      <Download size={16} />
                    </a>
                  )}
                  {["failed", "cancelled", "interrupted"].includes(j.state) && (
                    <IconButton
                      label="Retry"
                      onClick={() => jobAction(j.id, "retry")}
                    >
                      <RefreshCw size={15} />
                    </IconButton>
                  )}
                  {["running", "queued"].includes(j.state) ? (
                    <IconButton
                      label="Cancel"
                      onClick={() => jobAction(j.id, "cancel")}
                    >
                      <X size={15} />
                    </IconButton>
                  ) : (
                    j.state !== "cancelling" && (
                      <IconButton
                        label="Delete now"
                        onClick={() => jobAction(j.id, "delete")}
                      >
                        <Trash2 size={15} />
                      </IconButton>
                    )
                  )}
                </div>
              </div>
              {j.state === "running" && j.progress != null && (
                <progress value={j.progress} max="100" />
              )}
              {j.error && <p className="job-error">{j.error}</p>}
              {j.note && <small>{j.note}</small>}
              {j.spec.operation === "compress" && j.size != null && s.size && (
                <small>
                  {size(s.size)} → {size(j.size)} ·{" "}
                  {Math.round(100 * (1 - j.size / s.size))}% saved
                </small>
              )}
            </div>
          );
        })
      )}
    </section>
  );
}
