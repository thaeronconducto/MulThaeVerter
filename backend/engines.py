"""Native converters. Every invocation writes into its own job directory."""

import os
import re
import shutil
import subprocess
import zipfile
from collections import deque
from pathlib import Path

from . import catalog, pdf_catalog
from .inspectors import command, probe


STORED_FORMATS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".avif", ".heic", ".mp3", ".m4a",
                  ".mp4", ".mov", ".zip", ".epub", ".docx", ".xlsx", ".pptx", ".odt", ".ods", ".odp"}


def archive(files, dest):
    used = set()
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED, compresslevel=4) as z:
        for path, name in files:
            name = Path(name).name
            stem, suffix = Path(name).stem, Path(name).suffix
            i, candidate = 2, name
            while candidate.casefold() in used:
                candidate = f"{stem} ({i}){suffix}"
                i += 1
            used.add(candidate.casefold())
            method = zipfile.ZIP_STORED if suffix.lower() in STORED_FORMATS else zipfile.ZIP_DEFLATED
            z.write(path, candidate, compress_type=method)
    return dest


def many(paths, dest):
    if len(paths) == 1:
        return paths[0]
    return archive([(p, p.name) for p in paths], dest.with_suffix(".zip"))


class VideoSizeEstimate:
    def __init__(self, duration, max_size=None):
        self.duration = duration
        self.max_size = max_size
        self.seconds = 0.0
        self.written = 0
        self.rates = deque(maxlen=8)

    def sample(self, seconds, written):
        elapsed = seconds - self.seconds
        added = written - self.written
        # FFmpeg buffers its output. Wait for a substantial write before sampling.
        if elapsed <= 0 or added < 262144 or seconds >= self.duration:
            return None
        self.rates.append(added / elapsed)
        self.seconds, self.written = seconds, written
        if len(self.rates) < 2:
            return None
        remaining = self.duration - seconds
        bounds = [
            round(written + remaining * rate)
            for rate in (min(self.rates), max(self.rates))
        ]
        if self.max_size is not None:
            return [min(value, self.max_size) for value in bounds]
        return bounds


def media(src, dest, spec, report):
    target = dest.suffix[1:]
    info = probe(src)
    duration = float(info["format"].get("duration") or 0)
    args = [
        "ffmpeg",
        "-nostdin",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(src),
    ]
    if target in catalog.AUDIO:
        args += ["-map", "0:a:0", "-vn"]
        if target == "wav":
            args += ["-c:a", "pcm_s16le", "-ar", "48000", "-ac", "2"]
        else:
            args += [
                "-c:a",
                "libmp3lame" if target == "mp3" else "aac",
                "-ar",
                "48000",
                "-ac",
                "2",
                "-b:a",
                str(spec["bitrate"]) + "k",
            ]
    else:
        cap = spec["resolution"]
        scale = f"scale=w='if(gte(iw,ih),-2,trunc(min(iw,{cap})/2)*2)':h='if(gte(iw,ih),trunc(min(ih,{cap})/2)*2,-2)'"
        args += ["-map", "0:V:0", "-map", "0:a:0?", "-vf", scale, "-pix_fmt", "yuv420p"]
        if target == "avi":
            args += [
                "-c:v",
                "mpeg4",
                "-q:v",
                str(max(2, round((100 - spec["quality"]) / 5))),
                "-c:a",
                "libmp3lame",
            ]
        else:
            args += [
                "-c:v",
                "libx264",
                "-crf",
                str(round(36 - spec["quality"] * 0.18)),
                "-preset",
                "fast",
                "-movflags",
                "+faststart",
                "-c:a",
                "aac",
            ]
        args += ["-b:a", str(spec["bitrate"]) + "k"]
    report("Encoding", None)
    written = 0
    estimate = VideoSizeEstimate(
        duration, src.stat().st_size if spec["operation"] == "compress" else None
    )
    with (dest.parent / "ffmpeg.log").open("w+") as log:
        with subprocess.Popen(
            args + ["-progress", "pipe:1", "-nostats", str(dest)],
            stdout=subprocess.PIPE,
            stderr=log,
            text=True,
        ) as proc:
            for line in proc.stdout:
                key, _, val = line.strip().partition("=")
                if key == "total_size" and val.isdigit():
                    written = int(val)
                elif key == "out_time_us" and val.isdigit() and duration:
                    seconds = int(val) / 1e6
                    percent = min(99, 100 * seconds / duration)
                    bounds = (
                        estimate.sample(seconds, written)
                        if target in catalog.VIDEO
                        else None
                    )
                    if bounds:
                        report("Encoding", percent, bounds)
                    else:
                        report("Encoding", percent)
            if proc.wait():
                log.seek(0)
                raise ValueError(log.read()[-450:] or "Media encoding failed.")
    return dest


def image(src, dest, spec):
    from PIL import Image

    ext, target = src.suffix[1:], dest.suffix[1:]
    if ext in catalog.RAW:
        developed = dest.parent / "developed.tiff"
        if target == "png":
            from . import raw_photo

            with raw_photo.developed_frame(src) as frame:
                return raw_photo.save_png(frame, dest, spec)
        command(["dcraw_emu", "-w", "-T", "-Z", developed, src])
        src = developed
    if ext == "svg":
        rendered = dest.parent / "vector.png"
        command(["rsvg-convert", "--output", rendered, src])
        src = rendered
    if target == "pdf":
        raster = image(src, dest.with_name("page.png"), spec)
        with Image.open(raster) as im:
            rgba = im.convert("RGBA")
            sheet = Image.new("RGB", rgba.size, "white")
            sheet.paste(rgba, mask=rgba.getchannel("A"))
            sheet.save(dest, "PDF", resolution=150)
        return dest
    animation_formats = ("gif", "webp", "png", "avif")
    if ext in animation_formats and target in animation_formats:
        with Image.open(src) as original:
            if getattr(original, "is_animated", False):
                return animated_image(original, dest, spec)
    input_name = str(src) + "[0]"
    args = ["convert", input_name, "-coalesce", "-auto-orient"]
    crop = spec.get("crop")
    if crop:
        bounds = f"{crop['width']}x{crop['height']}+{crop['x']}+{crop['y']}"
        args += ["+repage", "-crop", bounds, "+repage"]
    w, h = spec.get("width"), spec.get("height")
    if w or h:
        args += [
            "-resize",
            f"{w or ''}x{h or ''}" + ("!" if w and h and not spec["aspect"] else ""),
        ]
    if target in ("jpg", "bmp"):
        args += ["-background", "white", "-alpha", "remove", "-alpha", "off"]
    if target == "ico":
        args += ["-resize", "256x256>", "-define", "icon:auto-resize=256,128,64,32,16"]
    if target == "tiff":
        args += ["-compress", "Zip"]
    if target == "avif":
        # Normalize palette, grayscale and HEIF color spaces before AV1 encoding.
        raster = dest.with_name(dest.stem + "-rgba.png")
        command(args + ["-colorspace", "sRGB", "PNG32:" + str(raster)])
        with Image.open(raster) as pixels:
            pixels.save(dest, "AVIF", quality=spec["quality"], speed=8)
        return dest
    args += ["-quality", str(spec["quality"]), str(dest)]
    command(args)
    return dest


def animated_image(original, dest, spec):
    from PIL import Image

    frames, delays = [], []
    loop = original.info.get("loop", 0)
    w, h = spec.get("width"), spec.get("height")
    for n in range(original.n_frames):
        original.seek(n)
        frame = original.convert("RGBA")
        if w or h:
            if spec["aspect"] or not (w and h):
                ratio = min(
                    w / frame.width if w else float("inf"),
                    h / frame.height if h else float("inf"),
                )
                dims = (
                    max(1, round(frame.width * ratio)),
                    max(1, round(frame.height * ratio)),
                )
            else:
                dims = (w, h)
            frame = frame.resize(dims, Image.Resampling.LANCZOS)
        frames.append(frame)
        delays.append(round(original.info.get("duration") or 100))
    options = dict(save_all=True, append_images=frames[1:], duration=delays, loop=loop)
    if dest.suffix in (".webp", ".avif"):
        options["quality"] = spec["quality"]
    frames[0].save(dest, **options)
    return dest


def pdf(srcs, dest, spec, report):
    action, target = spec["operation"], spec["target"]
    if action == "compress":
        command(
            [
                "gs",
                "-dSAFER",
                "-dBATCH",
                "-dNOPAUSE",
                "-sDEVICE=pdfwrite",
                "-dCompatibilityLevel=1.5",
                "-dPDFSETTINGS="
                + (
                    "/screen"
                    if spec["quality"] < 50
                    else "/ebook"
                    if spec["quality"] < 85
                    else "/printer"
                ),
                "-sOutputFile=" + str(dest),
                srcs[0],
            ]
        )
        return dest
    if action in ("merge", "split", "extract", "delete", "reorder", "rotate"):
        import pikepdf

        with pikepdf.open(srcs[0]) as original:
            count = len(original.pages)
            groups = catalog.page_groups(spec["pages"], count)
            selected = [i for group in groups for i in group]
            if action == "merge":
                out = pikepdf.Pdf.new()
                for n, path in enumerate(srcs):
                    with pikepdf.open(path) as doc:
                        out.pages.extend(doc.pages)
                    report("Merging documents", (n + 1) * 99 / len(srcs))
                out.save(dest)
            elif action == "rotate":
                for i in set(selected):
                    original.pages[i].rotate(spec["angle"], relative=True)
                original.save(dest)
            else:
                if action == "split" and not spec["pages"].strip():
                    groups = [[i] for i in range(count)]
                if action == "delete":
                    selected = [i for i in range(count) if i not in selected]
                if not selected:
                    raise ValueError("Keep at least one page in the PDF.")
                if action != "split":
                    groups = [selected]
                paths = []
                for index, group in enumerate(groups):
                    out = pikepdf.Pdf.new()
                    out.pages.extend(original.pages[i] for i in group)
                    path = (
                        dest
                        if len(groups) == 1
                        else dest.with_stem(f"{dest.stem}-{index + 1}")
                    )
                    out.save(path)
                    paths.append(path)
                    report("Writing pages", (index + 1) * 99 / len(groups))
                return many(paths, dest)
        return dest
    import pymupdf as fitz

    with fitz.open(srcs[0]) as doc:
        pages = [i for g in catalog.page_groups(spec["pages"], len(doc)) for i in g]
        paths, text = [], []
        word = None
        if target == "docx":
            from docx import Document

            word = Document()
        for n, i in enumerate(pages):
            page = doc[i]
            if target in ("docx", "txt"):
                content = page.get_text(sort=True)
                text.append(content)
                if word is not None:
                    if n:
                        word.add_page_break()
                    for paragraph in content.split("\n\n"):
                        word.add_paragraph(paragraph.strip())
            else:
                raster = dest.parent / f"render-{n + 1}.png"
                page.get_pixmap(dpi=144, alpha=False).save(raster)
                path = (
                    dest if len(pages) == 1 else dest.with_stem(f"{dest.stem}-{n + 1}")
                )
                paths.append(image(raster, path, spec))
            report("Processing pages", (n + 1) * 99 / len(pages))
        if target in ("docx", "txt") and not any(t.strip() for t in text):
            raise ValueError("This scan has no selectable text. Run OCR first.")
        if word is not None:
            word.save(dest)
        elif target == "txt":
            dest.write_text("\n\n".join(text))
        else:
            return many(paths, dest)
    return dest


def office(src, dest):
    target = dest.suffix[1:]
    out = dest.parent / ("office-" + target)
    out.mkdir(exist_ok=True)
    profile = (dest.parent / "lo-profile").resolve().as_uri()
    filt = {
        "doc": "doc:MS Word 97",
        "ppt": "ppt:MS PowerPoint 97",
        "xls": "xls:MS Excel 97",
        "txt": "txt:Text (encoded):UTF8",
        "csv": "csv:Text - txt - csv (StarCalc):44,34,76,1,,0,false,true,false,false,false,-1",
        "tsv": "csv:Text - txt - csv (StarCalc):9,34,76,1,,0,false,true,false,false,false,-1",
    }.get(target, target)
    args = ["soffice", "-env:UserInstallation=" + profile, "--headless", "--norestore"]
    if src.suffix == ".html":
        args += ["--infilter=HTML (StarWriter)"]
    if src.suffix in (".csv", ".tsv"):
        delim = "9" if src.suffix == ".tsv" else "44"
        args += ["--infilter=Text - txt - csv (StarCalc):" + delim + ",34,76,1"]
    command(
        args + ["--convert-to", filt, "--outdir", out, src],
        timeout=300,
        env={**os.environ, "SAL_USE_VCLPLUGIN": "svp"},
    )
    files = sorted(out.glob("*." + ("csv" if target == "tsv" else target)))
    if not files:
        raise ValueError("LibreOffice could not export this document.")
    if len(files) == 1:
        return files[0].replace(dest)
    return archive(
        [(p, p.stem + "." + target) for p in files], dest.with_suffix(".zip")
    )


def documents(src, dest):
    ext, target = src.suffix[1:], dest.suffix[1:]
    if ext in catalog.BOOKS:
        command(["ebook-convert", src, dest], timeout=600)
        return dest
    if ext == "md":
        if target == "txt":
            command(["pandoc", "--sandbox", src, "-t", "plain", "-o", dest])
            return dest
        html = dest if target == "html" else dest.with_name("markup.html")
        command(
            ["pandoc", "--sandbox", "-f", "markdown", "-t", "html", src, "-o", html]
        )
        if target == "html":
            return html
        return office(html, dest)
    if target == "md":
        if ext in ("doc", "rtf"):
            src = office(src, dest.with_name("intermediate.docx"))
        if ext == "txt":
            shutil.copyfile(src, dest)
            return dest
        command(["pandoc", "--sandbox", src, "-t", "gfm", "-o", dest])
        return dest
    return office(src, dest)


def repack(src, dest):
    with zipfile.ZipFile(src) as inp, zipfile.ZipFile(dest, "w") as out:
        for entry in sorted(inp.infolist(), key=lambda m: m.filename != "mimetype"):
            method = (
                zipfile.ZIP_STORED
                if entry.filename == "mimetype"
                else zipfile.ZIP_DEFLATED
            )
            out.writestr(
                entry.filename, inp.read(entry), compress_type=method, compresslevel=9
            )
    return dest


def validate(path, spec):
    if not path.is_file() or path.stat().st_size == 0:
        raise ValueError("The engine produced an empty result.")
    ext = path.suffix[1:]
    if ext in (*catalog.AUDIO, *catalog.VIDEO):
        if not probe(path).get("streams"):
            raise ValueError("The result contains no playable streams.")
    elif ext == "pdf":
        import pikepdf

        with pikepdf.open(
            path,
            password=spec.get("password", "") if spec["operation"] == "protect" else "",
        ) as doc:
            if not len(doc.pages):
                raise ValueError("The resulting PDF has no pages.")
    elif ext in catalog.IMAGES:
        command(["identify", "-ping", str(path) + "[0]"])
    elif ext == "zip" or ext in catalog.PACKAGES:
        with zipfile.ZipFile(path) as z:
            if not z.namelist() or z.testzip():
                raise ValueError("The output package is incomplete.")
    elif ext in ("azw3", "mobi"):
        with path.open("rb") as f:
            f.seek(60)
            if f.read(8) != b"BOOKMOBI":
                raise ValueError("Invalid e-book container.")
    elif ext in ("doc", "xls", "ppt"):
        with path.open("rb") as f:
            if f.read(8) != bytes.fromhex("d0cf11e0a1b11ae1"):
                raise ValueError("Invalid Office document.")


def convert(sources, paths, spec, folder, report):
    meta = sources[0]
    name = (
        re.sub(r"[^\w .()-]+", "_", Path(meta["name"]).stem).strip(" .")[:100]
        or "conversion"
    )
    dest = folder / f"{name}-converted.{spec['target']}"
    src = paths[0]
    if meta["ext"] == "youtube":
        from .youtube import source_media

        src = source_media(meta, spec, folder, report)
    report("Converting", None)
    if spec["operation"] in pdf_catalog.TOOLS:
        from . import pdf_processing

        params = {
            **spec.get("params", {}),
            "names": [Path(s["name"]).stem for s in sources],
        }
        result = pdf_processing.process(
            paths, dest, spec["operation"], params, report, spec.get("password", "")
        )
    elif spec["operation"] == "merge":
        pdfs = [
            p if item["ext"] == "pdf" else image(p, folder / f"merge-{i}.pdf", spec)
            for i, (item, p) in enumerate(zip(sources, paths))
        ]
        result = pdf(pdfs, dest, spec, report)
    elif meta["ext"] == "pdf":
        result = pdf(paths, dest, spec, report)
    elif meta["family"] in ("Audio", "Video", "YouTube"):
        result = media(src, dest, spec, report)
    elif meta["family"] == "Images":
        result = image(src, dest, spec)
    elif spec["operation"] == "compress":
        result = repack(src, dest)
    else:
        result = documents(src, dest)
    report("Verifying output", None)
    validate(result, spec)
    note = ""
    if spec["operation"] == "compress" and result.stat().st_size >= src.stat().st_size:
        shutil.copyfile(src, dest)
        result = dest
        note = "Original retained. It is already smaller or the same size."
    return result, note
