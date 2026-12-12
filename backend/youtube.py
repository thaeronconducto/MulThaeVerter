"""Publish a validated YouTube download once for jobs sharing a source."""

import fcntl
import json
import time
from pathlib import Path
import yt_dlp
from . import catalog, store
from .inspectors import probe, youtube_error


def download(meta, resolution, folder, report):
    last = 0.0

    def progress(data):
        nonlocal last
        if time.monotonic() - last < 0.25:
            return
        last = time.monotonic()
        total = data.get("total_bytes") or data.get("total_bytes_estimate")
        report(
            "Downloading",
            min(99, 100 * data.get("downloaded_bytes", 0) / total) if total else None,
        )

    fmt = "bestaudio/best" if resolution == 0 else "bv*+ba/b"
    report("Fetching video", None)
    opts = {
        "format": fmt,
        "format_sort": [f"res:{resolution}"],
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "outtmpl": str(folder / "download.%(ext)s"),
        "progress_hooks": [progress],
        "socket_timeout": 30,
        "js_runtimes": {"node": {}},
        "noprogress": True,
    }
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(meta["url"], download=True)
        candidate = Path(ydl.prepare_filename(info))
    if candidate.exists():
        return candidate
    return next(
        p for p in folder.glob("download.*") if p.suffix not in (".part", ".ytdl")
    )


def batch_resolution(source_id):
    with store.db() as c:
        rows = c.execute(
            """SELECT spec FROM jobs JOIN inputs ON jobs.id=inputs.job
                          WHERE inputs.source=? AND jobs.state IN ('queued','running')""",
            (source_id,),
        )
        specs = [json.loads(row[0]) for row in rows]
    return max(
        (s["resolution"] for s in specs if s["target"] in catalog.VIDEO), default=0
    )


def source_media(meta, spec, folder, report):
    cache = store.source_path(meta).parent
    cache.mkdir(parents=True, exist_ok=True)
    report("Waiting for source", None)
    with (cache / "download.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        needed = spec["resolution"] if spec["target"] in catalog.VIDEO else 0
        for file in sorted(cache.glob("source-*")):
            capacity = int(file.stem.split("-")[1])
            if capacity >= needed:
                return file
        failed = cache / "retrieval-error.json"
        if failed.exists():
            error = json.loads(failed.read_text())
            if error["time"] >= spec.get("queued_at", 0):
                raise ValueError(error["message"])
        capacity = max(needed, batch_resolution(meta["id"]))
        try:
            result = download(meta, capacity, folder, report)
        except yt_dlp.utils.DownloadError as exc:
            reason = youtube_error(exc)
            temp = cache / "retrieval-error.tmp"
            temp.write_text(json.dumps({"time": time.time(), "message": reason}))
            temp.replace(failed)
            raise ValueError(reason) from exc
        if not probe(result).get("streams"):
            raise ValueError("The downloaded source contains no playable media.")
        return result.replace(cache / f"source-{capacity}{result.suffix}")
