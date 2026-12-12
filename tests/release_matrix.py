"""Exercise shipped routes with real files in the release image. See README."""

import concurrent.futures
import json
import os
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

import pymupdf as fitz
from docx import Document
from PIL import Image
from backend import catalog, engines
from backend.api import Spec
from backend.inspectors import command, probe

ROOT = Path(tempfile.mkdtemp(prefix="mult-matrix-"))
BASE = Spec(sources=["fixture"], target="png").model_dump()


def make_office_files():
    word = Document()
    word.add_heading("Conversion fixture", 1)
    word.add_paragraph("Editable text with café, 12.50, and a second paragraph.")
    word.save(ROOT / "seed.docx")
    for fmt in ("doc", "rtf", "odt"):
        folder = ROOT / f"writer-{fmt}"
        folder.mkdir()
        engines.office(ROOT / "seed.docx", folder / f"seed.{fmt}").replace(
            ROOT / f"seed.{fmt}"
        )
    (ROOT / "seed.md").write_text("# Conversion fixture\n\nA **bold** sentence.")
    (ROOT / "seed.txt").write_text("A plain text fixture.\nSecond line.")
    (ROOT / "seed.html").write_text(
        "<html><body><h1>Conversion fixture</h1><p>Editable text.</p></body></html>"
    )
    ns = 'xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"'
    sheets = (
        "<office:spreadsheet>"
        + "".join(
            f'<table:table table:name="{s}"><table:table-row><table:table-cell office:value-type="string"><text:p>{s} data</text:p></table:table-cell></table:table-row></table:table>'
            for s in ("North", "South")
        )
        + "</office:spreadsheet>"
    )
    (ROOT / "seed.fods").write_text(
        f'<office:document {ns} xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" office:mimetype="application/vnd.oasis.opendocument.spreadsheet" office:version="1.2"><office:body>{sheets}</office:body></office:document>'
    )
    slides = '<office:presentation><draw:page draw:name="Slide 1"><draw:frame><draw:text-box><text:p>Slide one</text:p></draw:text-box></draw:frame></draw:page></office:presentation>'
    (ROOT / "seed.fodp").write_text(
        f'<office:document {ns} xmlns:draw="urn:oasis:names:tc:opendocument:xmlns:drawing:1.0" office:mimetype="application/vnd.oasis.opendocument.presentation" office:version="1.2"><office:body>{slides}</office:body></office:document>'
    )
    for flat, native, family, formats in [
        ("fods", "ods", "spreadsheet", ("xls", "xlsx")),
        ("fodp", "odp", "presentation", ("ppt", "pptx")),
    ]:
        mime = "application/vnd.oasis.opendocument." + family
        body = (
            (ROOT / ("seed." + flat))
            .read_text()
            .replace("<office:document ", "<office:document-content ")
            .replace("</office:document>", "</office:document-content>")
        )
        manifest = f'<manifest:manifest xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0" manifest:version="1.2"><manifest:file-entry manifest:full-path="/" manifest:media-type="{mime}"/><manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml"/></manifest:manifest>'
        with zipfile.ZipFile(ROOT / ("seed." + native), "w") as z:
            z.writestr("mimetype", mime)
            z.writestr("content.xml", body)
            z.writestr("META-INF/manifest.xml", manifest)
        for fmt in formats:
            folder = ROOT / f"office-{fmt}"
            folder.mkdir()
            engines.office(ROOT / ("seed." + native), folder / ("seed." + fmt)).replace(
                ROOT / ("seed." + fmt)
            )
    for fmt, d in [("csv", ","), ("tsv", "\t")]:
        (ROOT / ("seed." + fmt)).write_text("Region" + d + "Value\nNorth" + d + "12\n")
    command(
        [
            "pandoc",
            ROOT / "seed.md",
            "--metadata",
            "title=Conversion fixture",
            "-o",
            ROOT / "seed.epub",
        ]
    )
    for fmt in ("mobi", "azw3"):
        command(["ebook-convert", ROOT / "seed.epub", ROOT / ("seed." + fmt)])


def fixtures():
    with fitz.open() as doc:
        for i in range(3):
            doc.new_page().insert_text((72, 72), "Page " + str(i + 1))
        doc.save(ROOT / "seed.pdf")
    im = Image.new("RGBA", (64, 48), (120, 160, 70, 200))
    im.putpixel((20, 20), (120, 20, 13, 0))
    im.save(ROOT / "seed.png")
    for ext in (*catalog.IMAGES, "psd"):
        if ext != "png":
            args = ["convert", ROOT / "seed.png"]
            if ext == "psd":
                args += [ROOT / "seed.png", ROOT / "seed.png"]
            command(args + [ROOT / ("seed." + ext)])
    (ROOT / "seed.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="60" height="40"><circle cx="20" cy="20" r="15" fill="green"/></svg>'
    )
    command(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=1",
            "-ar",
            "48000",
            ROOT / "seed.wav",
        ]
    )
    for ext in catalog.AUDIO_IN:
        if ext != "wav":
            command(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-i",
                    ROOT / "seed.wav",
                    ROOT / ("seed." + ext),
                ]
            )
    command(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=blue:s=72x128:d=1:r=25",
            "-i",
            ROOT / "seed.wav",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-shortest",
            ROOT / "seed.mp4",
        ]
    )
    for ext in catalog.VIDEO_IN:
        if ext != "mp4":
            command(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-i",
                    ROOT / "seed.mp4",
                    ROOT / ("seed." + ext),
                ]
            )
    make_office_files()


def case(src, target, action="convert", **custom):
    spec = {**BASE, "target": target, "operation": action, **custom}
    ext = catalog.extension(src.name)
    with tempfile.TemporaryDirectory(dir=ROOT) as temp:
        folder = Path(temp)
        srcs = [src, src] if action == "merge" else [src]
        meta = {"ext": ext, "name": src.name, "family": catalog.family(ext)}
        out, note = engines.convert(
            [meta] * len(srcs), srcs, spec, folder, lambda *_: None
        )
        if target in catalog.AUDIO:
            st = probe(out)["streams"]
            assert st[0]["codec_type"] == "audio" and len(st) == 1
        if target in catalog.VIDEO:
            st = next(s for s in probe(out)["streams"] if s["codec_type"] == "video")
            assert st["width"] < st["height"] and st["width"] <= 72
        if target == "docx" and ext == "pdf":
            assert "Page 1" in " ".join(p.text for p in Document(out).paragraphs)
        if out.suffix == ".pdf" and ext == "pdf" and action != "compress":
            with fitz.open(out) as doc:
                expected = {
                    "merge": ["Page 1", "Page 2", "Page 3"] * 2,
                    "reorder": ["Page 3", "Page 1", "Page 2"],
                    "extract": ["Page 2"],
                    "delete": ["Page 1", "Page 3"],
                    "rotate": ["Page 1", "Page 2", "Page 3"],
                }
                assert [p.get_text().strip() for p in doc] == expected[action]
                if action == "rotate":
                    assert doc[1].rotation == 90
        if ext in ("xlsx", "xls", "ods") and target in ("csv", "tsv"):
            with zipfile.ZipFile(out) as z:
                assert len(z.namelist()) == 2 and all(
                    n.endswith("." + target) for n in z.namelist()
                )
        if action == "compress":
            assert out.stat().st_size <= src.stat().st_size
    return f"{ext}/{action}/{target}"


def main():
    fixtures()
    sources = {catalog.extension(p.name): p for p in ROOT.glob("seed.*")}
    raw_dir = os.getenv("RAW_FIXTURES", "")
    if raw_dir:
        sources.update(
            {
                catalog.extension(p.name): p
                for p in Path(raw_dir).iterdir()
                if catalog.extension(p.name) in catalog.RAW
            }
        )
    routes = [
        (src, t, "convert", {"width": 64} if ext in catalog.IMAGE_IN else {})
        for ext, src in sources.items()
        for t in catalog.outputs(ext)
    ]
    routes += [
        (src, e, "compress", {})
        for e, src in sources.items()
        if catalog.compressible(e)
    ]
    routes += [
        (sources["pdf"], "pdf", a, {"pages": p})
        for a, p in [
            ("merge", ""),
            ("split", "1-2,3"),
            ("extract", "2"),
            ("delete", "2"),
            ("rotate", "2"),
            ("reorder", "3,1,2"),
        ]
    ]
    failures = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        tasks = {
            pool.submit(case, s, t, a, **kw): (s.suffix, t, a) for s, t, a, kw in routes
        }
        for n, future in enumerate(concurrent.futures.as_completed(tasks), 1):
            try:
                future.result()
            except Exception as e:
                failures.append((tasks[future], repr(e)))
                print("FAIL", failures[-1], flush=True)
            if n % 40 == 0:
                print(f"{n}/{len(routes)} checked", flush=True)
    print(
        json.dumps(
            {
                "checked": len(routes),
                "failed": failures,
                "missing_raw": sorted(set(catalog.RAW) - sources.keys()),
            }
        ),
        flush=True,
    )
    return bool(failures)


if __name__ == "__main__":
    try:
        sys.exit(main())
    finally:
        shutil.rmtree(ROOT, ignore_errors=True)
