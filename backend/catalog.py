"""Conversion routes shared by source inspection, the API, and job execution."""

from pathlib import Path
from . import pdf_catalog

AUDIO = ("mp3", "m4a", "wav")
VIDEO = ("mp4", "mov", "avi")
AUDIO_IN = AUDIO + ("aac", "flac", "ogg", "opus", "aiff", "wma")
VIDEO_IN = VIDEO + ("webm", "mkv", "m4v", "mpeg", "ts")
IMAGES = ("jpg", "png", "webp", "avif", "gif", "heic", "bmp", "tiff", "ico")
RAW = ("cr3", "nef", "arw", "raf", "orf")
CROP_IMAGES = ("jpg", "png", "webp")
IMAGE_IN = IMAGES + ("svg", "psd") + RAW
TEXT = ("doc", "docx", "odt", "rtf", "txt", "md", "html")
SHEETS = ("xls", "xlsx", "csv", "tsv", "ods")
SLIDES = ("ppt", "pptx", "odp")
BOOKS = ("epub", "mobi", "azw3")
PACKAGES = ("docx", "xlsx", "pptx", "odt", "ods", "odp", "epub")
ALIASES = {
    "jpeg": "jpg",
    "heif": "heic",
    "tif": "tiff",
    "htm": "html",
    "markdown": "md",
}
FAMILIES = {
    "Audio": AUDIO_IN,
    "Video": VIDEO_IN,
    "Images": IMAGE_IN,
    "Documents": TEXT,
    "Spreadsheets": SHEETS,
    "Presentations": SLIDES,
    "E-books": BOOKS,
    "PDF": ("pdf",),
}
PDF_TOOLS = ("merge", "split", "extract", "reorder", "rotate", "delete", "compress")


def extension(name):
    ext = Path(name).suffix.lower().lstrip(".")
    return ALIASES.get(ext, ext)


def family(ext):
    return next((name for name, formats in FAMILIES.items() if ext in formats), None)


def outputs(ext, has_audio=True, has_video=True):
    if ext in AUDIO_IN:
        return list(AUDIO)
    if ext in VIDEO_IN or ext == "youtube":
        return list((AUDIO if has_audio else ()) + (VIDEO if has_video else ()))
    if ext in IMAGE_IN:
        return list(IMAGES + ("pdf",))
    if ext == "pdf":
        return list(("docx", "txt") + IMAGES)
    for group in (TEXT, SHEETS, SLIDES, BOOKS):
        if ext in group:
            return [x for x in (*group, "pdf") if x != ext]
    return []


def compressible(ext):
    return ext in (*AUDIO, *VIDEO, *IMAGES, *PACKAGES, "pdf") and ext != "wav"


def validate_settings(source, spec):
    ext = source["ext"]
    kind, target = spec["operation"], spec["target"]
    crop = spec.get("crop")
    if crop:
        if kind != "convert":
            raise ValueError("Choose Convert to crop an image.")
        if ext in CROP_IMAGES and source.get("frames") == 1:
            if (crop["x"] + crop["width"] > source["width"] or
                    crop["y"] + crop["height"] > source["height"]):
                raise ValueError("The crop extends past the edge of this image.")
        elif ext not in RAW or target != "png":
            raise ValueError("Choose a static JPG, PNG, WebP, or a RAW photo exported to PNG.")
    if source.get("locked") and kind != "unlock":
        raise ValueError("Use Unlock with password first.")
    if kind in pdf_catalog.TOOLS:
        if ext != "pdf" or target != pdf_catalog.TOOLS[kind]["target"]:
            raise ValueError("Choose a PDF input and the output for this tool.")
        pdf_catalog.validate(kind, spec.get("params", {}))
        return
    if kind == "merge" and ext in IMAGE_IN and target == "pdf":
        return
    if kind == "convert" and target not in source["outputs"]:
        raise ValueError(f"{source['name']} cannot be converted to {target.upper()}.")
    if kind == "compress" and (not compressible(ext) or target != ext):
        raise ValueError(f"Compression is unavailable for {ext.upper()}.")
    if kind not in ("convert", "compress") and (
        kind not in PDF_TOOLS or ext != "pdf" or target != "pdf"
    ):
        raise ValueError("Choose a compatible PDF operation.")
    if spec["bitrate"] not in (128, 192, 256, 320) or spec["resolution"] not in (
        360,
        480,
        720,
        1080,
        2160,
    ):
        raise ValueError("Unsupported media preset.")


def estimate(source, spec):
    duration = source.get("duration")
    if not duration:
        return None
    target = spec["target"]
    if target in ("mp3", "m4a"):
        return round(duration * spec["bitrate"] * 1000 / 8)
    if target == "wav":
        return round(duration * 48000 * 2 * 2 + 44)
    return None


def page_groups(value, count):
    """Comma separates groups for splitting. Ranges preserve page order."""
    if not value.strip():
        return [list(range(count))]
    groups = []
    for part in value.split(","):
        ends = part.strip().split("-")
        if len(ends) > 2 or not all(s.strip().isdigit() for s in ends):
            raise ValueError("Use page numbers and ranges, for example 1-3,5.")
        start, end = int(ends[0]), int(ends[-1])
        if not (1 <= start <= count and 1 <= end <= count):
            raise ValueError(f"Page numbers must be between 1 and {count}.")
        step = 1 if end >= start else -1
        groups.append(list(range(start - 1, end - 1 + step, step)))
    return groups
