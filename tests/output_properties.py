"""Check details that a readable container and correct extension alone cannot prove."""

import tempfile
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
import pymupdf
from PIL import Image, ImageChops, ImageOps
from backend import catalog, engines, raw_photo
from backend.api import Spec
from backend.inspectors import command, probe


def exercise(root):
    base = Spec(sources=["fixture"], target="png").model_dump()
    # A RAW preview and its final crop must agree in oriented source coordinates.
    developed = root / "developed.tiff"
    pixels = Image.new("RGB", (40, 60), "navy")
    pixels.paste((245, 120, 35), (8, 15, 20, 35))
    pixels.save(developed)
    crop = {"x": 7, "y": 12, "width": 24, "height": 30}
    cropped = raw_photo.save_png(developed, root / "close-up.png", {**base, "crop": crop})
    with Image.open(cropped) as result:
        assert result.size == (24, 30) and result.info.get("icc_profile")
        assert ImageChops.difference(result, pixels.crop((7, 12, 31, 42))).getbbox() is None
    try:
        raw_photo.save_png(developed, cropped, {**base, "crop": {**crop, "x": 23}})
    except ValueError:
        pass
    else:
        raise AssertionError("A crop beyond the source was accepted")
    # Static photos use the displayed orientation and crop before resize.
    for ext in catalog.CROP_IMAGES:
        src = root / f"oriented.{ext}"
        exif = Image.Exif()
        exif[274] = 6
        pixels.save(src, exif=exif)
        with Image.open(src) as original:
            oriented = ImageOps.exif_transpose(original).convert("RGB")
        preview = raw_photo.image_preview(src)
        assert (preview["width"], preview["height"]) == oriented.size
        region = {"x": 30, "y": 5, "width": 24, "height": 20}
        spec = {**base, "crop": region}
        out = engines.image(src, root / f"{ext}-crop.png", spec)
        with Image.open(out) as cropped:
            expected = oriented.crop((30, 5, 54, 25))
            assert cropped.size == expected.size, (ext, cropped.size)
            difference = ImageChops.difference(cropped.convert("RGB"), expected)
            assert max(hi for lo, hi in difference.getextrema()) <= 3, ext
        resized = engines.image(src, root / f"{ext}-small.webp", {**spec, "width": 12})
        with Image.open(resized) as result:
            assert result.size == (12, 10)
    print("Static JPG, PNG and WebP crops matched oriented previews and resized correctly.", flush=True)
    # Unequal delays, a transparent background, and visibly different frames.
    frames = []
    for n in range(3):
        im = Image.new("RGBA", (40, 24), (0, 0, 0, 0))
        im.paste((40 + n * 65, 80, 90, 255), (2 + n * 7, 4, 12 + n * 7, 16))
        frames.append(im)
    for src_fmt in ("gif", "webp", "png", "avif"):
        src = root / f"animation.{src_fmt}"
        frames[0].save(
            src,
            save_all=True,
            append_images=frames[1:],
            duration=[100, 200, 300],
            loop=0,
        )
        for fmt in ("gif", "webp", "png", "avif"):
            out = engines.image(
                src, root / f"{src_fmt}-out.{fmt}", {**base, "width": 20}
            )
            with Image.open(out) as result:
                assert result.size == (20, 12) and result.n_frames == 3, (src_fmt, fmt)
                for i in range(3):
                    result.seek(i)
                    result.load()
                    assert result.convert("RGBA").getpixel((0, 0))[3] < 10, (
                        src_fmt,
                        fmt,
                        "alpha",
                    )
                    if "duration" in result.info:
                        assert abs(result.info["duration"] - (i + 1) * 100) <= 10, (
                            src_fmt,
                            fmt,
                            result.info,
                        )
    print(
        "16 animation pairs preserved frame count, timing, dimensions and transparency.",
        flush=True,
    )
    for ext in ("mp3", "m4a", "wav", "mp4", "mov", "avi"):
        for orientation, (w, h) in {
            "portrait": (480, 800),
            "landscape": (800, 480),
        }.items():
            src = root / f"{orientation}.mp4"
            if not src.exists():
                command(
                    [
                        "ffmpeg",
                        "-v",
                        "error",
                        "-f",
                        "lavfi",
                        "-i",
                        f"color=green:s={w}x{h}:r=12:d=1",
                        "-f",
                        "lavfi",
                        "-i",
                        "sine=duration=1",
                        "-c:v",
                        "libx264",
                        "-pix_fmt",
                        "yuv420p",
                        "-shortest",
                        src,
                    ]
                )
            out = engines.media(
                src,
                root / f"{orientation}-out.{ext}",
                {**base, "resolution": 360, "target": ext},
                lambda *_: None,
            )
            streams = probe(out)["streams"]
            enc = {
                "mp3": "mp3",
                "m4a": "aac",
                "wav": "pcm_s16le",
                "mp4": "h264",
                "mov": "h264",
                "avi": "mpeg4",
            }[ext]
            assert streams[0]["codec_name"] == enc
            if ext in catalog.VIDEO:
                assert (streams[0]["width"], streams[0]["height"]) == (
                    (360, 600) if w < h else (600, 360)
                )
            elif ext == "wav":
                assert (
                    streams[0]["sample_rate"] == "48000" and streams[0]["channels"] == 2
                )
    print(
        "All six media codecs and portrait/landscape resolution caps verified.",
        flush=True,
    )
    doc = root / "pages.pdf"
    with pymupdf.open() as pdf:
        for i in range(3):
            pdf.new_page().insert_text((72, 72), f"Marker {i + 1}")
        pdf.save(doc)
    split = engines.pdf(
        [doc],
        root / "split.pdf",
        {**base, "operation": "split", "target": "pdf", "pages": "3,1-2"},
        lambda *_: None,
    )
    with zipfile.ZipFile(split) as archive:
        parts = []
        for name in archive.namelist():
            with pymupdf.open(stream=archive.read(name), filetype="pdf") as pdf:
                parts.append([p.get_text().strip() for p in pdf])
        assert parts == [["Marker 3"], ["Marker 1", "Marker 2"]]
    print(
        "PDF split ZIP verified by reopening both outputs and reading page markers.",
        flush=True,
    )
    # Reopen converted books and follow their reading order in the EPUB spine.
    markdown = root / "chapters.md"
    markdown.write_text(
        "# Trailhead\n\nCedar needle marker.\n\n# Ridge\n\nMountain ridge marker."
    )
    epub = root / "chapters.epub"
    command(["pandoc", markdown, "--metadata", "title=Hike", "-o", epub])
    for target in ("epub", "mobi", "azw3"):
        book = epub
        if target != "epub":
            converted = engines.documents(epub, root / ("chapters." + target))
            book = root / (target + "-reopened.epub")
            engines.documents(converted, book)
        with zipfile.ZipFile(book) as archive:
            container = ET.fromstring(archive.read("META-INF/container.xml"))
            opf = container.find(".//{*}rootfile").get("full-path")
            package = ET.fromstring(archive.read(opf))
            files = {
                item.get("id"): item.get("href")
                for item in package.findall(".//{*}manifest/{*}item")
            }
            chapters = []
            for item in package.findall(".//{*}spine/{*}itemref"):
                path = Path(opf).parent / files[item.get("idref")]
                chapters.append(
                    " ".join(ET.fromstring(archive.read(str(path))).itertext())
                )
            first = next(
                i for i, text in enumerate(chapters) if "Cedar needle marker." in text
            )
            second = next(
                i for i, text in enumerate(chapters) if "Mountain ridge marker." in text
            )
            assert first < second, (target, chapters)
    print(
        "EPUB, MOBI and AZW3 reopened with both chapters in reading order.", flush=True
    )
    # An already minimally compressed package should return the exact original bytes.
    src = root / "small.epub"
    with zipfile.ZipFile(src, "w") as z:
        z.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
    tmp = root / "package"
    tmp.mkdir()
    out, note = engines.convert(
        [{"ext": "epub", "name": "small.epub", "family": "E-books"}],
        [src],
        {**base, "operation": "compress", "target": "epub"},
        tmp,
        lambda *_: None,
    )
    assert note and out.read_bytes() == src.read_bytes()
    print(
        "Original retained byte-for-byte for a package with no compression savings.",
        flush=True,
    )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        exercise(Path(temp))
