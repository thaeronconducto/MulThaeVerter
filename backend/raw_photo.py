import base64
import fcntl
import os
from contextlib import contextmanager
import io
import tempfile
from pathlib import Path

from PIL import Image, ImageCms, ImageOps

from .inspectors import command
from . import store


def develop(source, target):
    command(["dcraw_emu", "-w", "-q", "3", "-o", "1", "-g", "2.4", "12.92",
             "-T", "-Z", target, source])


@contextmanager
def developed_frame(source):
    """Lease an open file so an eviction cannot interrupt a preview or export."""
    limit = max(0, int(os.environ.get("MULT_RAW_CACHE_MIB", "256"))) * 2**20
    managed = source.parent.parent == store.ROOT / "sources"
    if not managed or not limit:
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "frame.tiff"
            develop(source, target)
            yield target
        return
    cache = source.parent / "raw-srgb-v1.tiff"
    lock_path = store.ROOT / "raw-cache.lock"
    with (source.parent / "raw-develop.lock").open("a") as source_lock:
        fcntl.flock(source_lock, fcntl.LOCK_EX)
        with lock_path.open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            handle = cache.open("rb") if cache.is_file() else None
            if handle:
                os.utime(handle.fileno())
        if handle is None:
            stage = cache.with_suffix(".partial.tiff")
            try:
                develop(source, stage)
                handle = stage.open("rb")
                with lock_path.open("a") as lock:
                    fcntl.flock(lock, fcntl.LOCK_EX)
                    size = os.fstat(handle.fileno()).st_size
                    if size <= limit:
                        entries = []
                        for path in cache.parent.parent.glob("*/" + cache.name):
                            try:
                                info = path.stat()
                            except FileNotFoundError:
                                continue
                            entries.append((info.st_mtime_ns, info.st_size, path))
                        total = size + sum(e[1] for e in entries)
                        for _, length, path in sorted(entries):
                            if total <= limit:
                                break
                            path.unlink(missing_ok=True)
                            total -= length
                        stage.replace(cache)
            finally:
                stage.unlink(missing_ok=True)
    with handle:
        yield handle


def read_pixels(developed):
    with Image.open(developed) as image:
        photo = ImageOps.exif_transpose(image).convert("RGB")
    photo.info.clear()
    return photo


def preview(source):
    with developed_frame(source) as developed:
        return image_preview(developed)


def image_preview(source):
    photo = read_pixels(source)
    width, height = photo.size
    photo.thumbnail((960, 960), Image.Resampling.LANCZOS)
    data = io.BytesIO()
    photo.save(data, "JPEG", quality=87)
    return {"width": width, "height": height,
            "src": "data:image/jpeg;base64," + base64.b64encode(data.getvalue()).decode("ascii")}


def save_png(developed, dest, spec):
    photo = read_pixels(developed)
    crop = spec.get("crop")
    if crop:
        x, y = crop["x"], crop["y"]
        right, bottom = x + crop["width"], y + crop["height"]
        if right > photo.width or bottom > photo.height:
            raise ValueError("The crop extends past the edge of this photo.")
        photo = photo.crop((x, y, right, bottom))
    w, h = spec.get("width"), spec.get("height")
    if w or h:
        if spec["aspect"] or not (w and h):
            factor = min(w / photo.width if w else float("inf"),
                         h / photo.height if h else float("inf"))
            w, h = max(1, round(photo.width * factor)), max(1, round(photo.height * factor))
        photo = photo.resize((w, h), Image.Resampling.LANCZOS)
    profile = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    photo.save(dest, "PNG", icc_profile=profile)
    return dest
