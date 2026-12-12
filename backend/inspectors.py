import json
import re
import subprocess
from urllib.parse import parse_qs, urlparse
from . import catalog, store


def command(args, **kwargs):
    proc = subprocess.run(
        [str(x) for x in args],
        capture_output=True,
        timeout=kwargs.pop("timeout", 300),
        **kwargs,
    )
    if proc.returncode:
        msg = proc.stderr.decode(errors="replace").strip().splitlines()
        raise ValueError(
            (msg[-1] if msg else "The conversion engine could not process this file.")[
                :450
            ]
        )
    return proc.stdout


def probe(path):
    return json.loads(
        command(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_format",
                "-show_streams",
                "-of",
                "json",
                path,
            ],
            timeout=45,
        )
    )


def inspect_file(meta):
    ext, path = meta["ext"], store.source_path(meta)
    if ext in (*catalog.AUDIO_IN, *catalog.VIDEO_IN):
        data = probe(path)
        streams = data.get("streams", [])
        video = next(
            (
                s
                for s in streams
                if s["codec_type"] == "video"
                and not s.get("disposition", {}).get("attached_pic")
            ),
            {},
        )
        audio = any(s["codec_type"] == "audio" for s in streams)
        if not video and not audio:
            raise ValueError("No audio or video stream found.")
        meta.update(
            duration=float(data["format"].get("duration", 0)),
            width=video.get("width"),
            height=video.get("height"),
        )
        meta["outputs"] = catalog.outputs(ext, audio, bool(video))
    elif ext == "pdf":
        import pymupdf as fitz

        with fitz.open(path) as doc:
            meta["locked"] = bool(
                doc.needs_pass or (doc.metadata or {}).get("encryption")
            )
            meta["pages"] = len(doc)
    elif ext in catalog.IMAGES:
        if ext in (*catalog.CROP_IMAGES, "gif", "avif"):
            from PIL import Image

            with Image.open(path) as image:
                width, height = image.size
                frames = getattr(image, "n_frames", 1)
                if ext in catalog.CROP_IMAGES and frames == 1:
                    if image.getexif().get(274) in (5, 6, 7, 8):
                        width, height = height, width
                    meta["can_crop"] = True
                meta.update(width=width, height=height, frames=frames)
            return meta
        frames = (
            command(["identify", "-ping", "-format", "%w %h\n", path], timeout=60)
            .decode()
            .splitlines()
        )
        if not frames:
            raise ValueError("Image could not be decoded.")
        w, h = frames[0].split()
        meta.update(width=int(w), height=int(h), frames=len(frames))
    return meta


def youtube_url(url):
    u = urlparse(url)
    if (
        u.scheme not in ("http", "https")
        or u.hostname
        not in (
            "youtube.com",
            "www.youtube.com",
            "m.youtube.com",
            "music.youtube.com",
            "youtu.be",
        )
        or u.username
        or u.password
        or u.port
    ):
        raise ValueError("Enter a YouTube video or playlist URL.")
    query = parse_qs(u.query)
    parts = u.path.strip("/").split("/")
    playlist = query.get("list", [""])[0]
    if parts[0] in ("watch", "playlist") and re.fullmatch(r"[A-Za-z0-9_-]+", playlist):
        return "https://www.youtube.com/playlist?list=" + playlist
    video = ""
    if u.hostname == "youtu.be" and len(parts) == 1:
        video = parts[0]
    elif parts == ["watch"]:
        video = query.get("v", [""])[0]
    elif len(parts) == 2 and parts[0] in ("shorts", "embed", "live"):
        video = parts[1]
    if not re.fullmatch(r"[A-Za-z0-9_-]{11}", video):
        raise ValueError("Enter a direct YouTube video, Short, or playlist link.")
    return "https://www.youtube.com/watch?v=" + video


def youtube_error(exc):
    message = str(exc)
    if "sign in to confirm" in message.lower():
        return "YouTube requires sign-in for this request. You can convert a local copy in File upload."
    return message[:450]


def youtube_sources(url):
    import yt_dlp

    url = youtube_url(url)
    opts = {
        "quiet": True,
        "no_warnings": True,
        "extract_flat": "in_playlist",
        "ignoreconfig": True,
        "socket_timeout": 20,
        "js_runtimes": {"node": {}},
    }
    with yt_dlp.YoutubeDL(opts) as ydl:
        try:
            data = ydl.extract_info(url, download=False)
        except yt_dlp.utils.DownloadError as exc:
            raise ValueError(youtube_error(exc)) from exc
    items = (
        data.get("entries")
        if data.get("_type") in ("playlist", "multi_video")
        else [data]
    )
    result = []
    for item in items or []:
        if not item or not item.get("id"):
            continue
        video_id = item["id"]
        if len(video_id) != 11 or not all(c.isalnum() or c in "-_" for c in video_id):
            continue
        meta = dict(
            id=store.uid(),
            ext="youtube",
            family="YouTube",
            name=item.get("title") or video_id,
            url="https://www.youtube.com/watch?v=" + video_id,
            duration=item.get("duration"),
            width=item.get("width"),
            height=item.get("height"),
            size=None,
            outputs=catalog.outputs("youtube"),
        )
        result.append(store.save_source(meta))
    if not result:
        raise ValueError("No available videos were found in this link.")
    return result
