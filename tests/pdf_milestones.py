"""Reopen and inspect every advanced PDF tool’s real output on the release engine."""

import base64
import io
import tempfile
import zipfile
from pathlib import Path
import pymupdf as pdf
from PIL import Image, ImageDraw, ImageFont
from openpyxl import load_workbook
from pptx import Presentation
from backend import pdf_catalog, engines
from backend.api import Spec


def run(root):
    src = root / "report.pdf"
    image = Image.new("RGB", (100, 45), "red")
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    png = buf.getvalue()
    with pdf.open() as doc:
        for i in range(3):
            p = doc.new_page(width=400, height=420)
            p.insert_text((30, 35), f"Chapter {i + 1}", fontsize=16)
            p.insert_text((30, 75), "CONFIDENTIAL", fontsize=16)
            p.insert_image(pdf.Rect(30, 90, 130, 135), stream=png)
            for y in (180, 210, 240):
                p.draw_line((40, y), (270, y))
            for x in (40, 150, 270):
                p.draw_line((x, 180), (x, 240))
            for x, y, text in [
                (45, 201, "Region"),
                (155, 201, "Units"),
                (45, 230, "North"),
                (155, 230, "12"),
            ]:
                p.insert_text((x, y), text)
        doc.set_toc([[1, "Opening", 1], [1, "Final", 3]])
        doc.set_metadata({"title": "Sensitive metadata"})
        doc.save(src)
    tested = set()

    def perform(tool, params=None, paths=None, password=""):
        paths = paths or [src]
        sources = [dict(name=p.name, ext="pdf", family="PDF") for p in paths]
        folder = Path(tempfile.mkdtemp(dir=root))
        spec = Spec(
            sources=["fixture"],
            operation=tool,
            target=pdf_catalog.TOOLS[tool]["target"],
            params=params or {},
        ).model_dump(exclude={"password"})
        spec["password"] = password
        out, _ = engines.convert(sources, paths, spec, folder, lambda *_: None)
        tested.add(tool)
        return out

    def mark(kind, rect, text="", **kw):
        return dict(kind=kind, page=1, rect=rect, text=text, size=13, **kw)

    top = [0.065, 0.11, 0.45, 0.20]
    edited = perform(
        "edit",
        {
            "marks": [
                mark("replace", top, "Publishable"),
                mark("text", [0.05, 0.68, 0.9, 0.77], "Added note"),
                mark("link", [0.1, 0.72, 0.6, 0.82], "https://example.org"),
                mark(
                    "image",
                    [0.6, 0.2, 0.9, 0.35],
                    image="data:image/png;base64," + base64.b64encode(png).decode(),
                ),
                mark("rectangle", [0.1, 0.7, 0.8, 0.8]),
                mark("ellipse", [0.3, 0.7, 0.8, 0.8]),
                mark("note", [0.1, 0.7, 0.2, 0.8], "Review"),
                mark("highlight", [0.1, 0.7, 0.3, 0.8]),
                mark("strikeout", [0.5, 0.7, 0.6, 0.8]),
            ]
        },
    )
    with pdf.open(edited) as d:
        assert (
            "CONFIDENTIAL" not in d[0].get_text() and "Publishable" in d[0].get_text()
        )
        assert (
            d[0].get_links()[0]["uri"] == "https://example.org"
            and len(list(d[0].annots())) == 3
        )
    result = perform("remove-annotations", paths=[edited])
    with pdf.open(result) as d:
        assert not list(d[0].annots() or [])
    form = perform(
        "create-form",
        {
            "marks": [
                mark("field", [0.1, 0.62, 0.75, 0.72], "Name"),
                mark("checkbox", [0.1, 0.78, 0.15, 0.83], "Accept"),
            ]
        },
    )
    filled = perform(
        "fill-sign",
        {
            "marks": [
                mark("fill", [0.1, 0.62, 0.75, 0.72], "Ada"),
                mark("check", [0.1, 0.78, 0.15, 0.83], "On"),
                mark("signature", [0.2, 0.82, 0.8, 0.94], "Ada Example"),
            ]
        },
        [form],
    )
    with pdf.open(filled) as d:
        values = {w.field_name: w.field_value for w in d[0].widgets()}
        assert (
            values["Name"] == "Ada"
            and values["Accept"] != "Off"
            and "Ada Example" in d[0].get_text()
        )
    flat = perform("flatten", paths=[filled])
    with pdf.open(flat) as d:
        assert not list(d[0].widgets() or []) and "Ada" in d[0].get_text()
    redacted = perform("redact", {"marks": [mark("redact", [0.05, 0.11, 0.55, 0.35])]})
    with pdf.open(src) as old, pdf.open(redacted) as d:
        assert len(d) == 3 and d.metadata.get("title") != "Sensitive metadata"
        assert all(not p.get_text().strip() for p in d)
        assert not d.embfile_names()
        im = d.extract_image(d[0].get_images()[0][0])
        pixels = Image.open(io.BytesIO(im["image"])).convert("RGB")
        assert pixels.getpixel(
            (round(0.15 * pixels.width), round(0.26 * pixels.height))
        ) == (0, 0, 0)
        assert all(
            d.extract_image(x[0])["image"]
            != old.extract_image(old[0].get_images()[0][0])["image"]
            for p in d
            for x in p.get_images()
        )
        assert all(
            b"CONFIDENTIAL" not in (d.xref_stream(i) or b"")
            for i in range(1, d.xref_length())
            if d.xref_is_stream(i)
        )
    protected = perform(
        "protect", {"permissions": "View only"}, password="test-password"
    )
    with pdf.open(protected) as d:
        assert (
            d.needs_pass
            and not d.authenticate("wrong")
            and d.authenticate("test-password")
        )
    unlocked = perform("unlock", paths=[protected], password="test-password")
    with pdf.open(unlocked) as d:
        assert not d.needs_pass and len(d) == 3
    water = perform("watermark", {"text": "PREVIEW"})
    with pdf.open(water) as d:
        assert "PREVIEW" in d[1].get_text()
    print(
        "Editor, signing, fields, permissions and permanent pixel redaction passed.",
        flush=True,
    )
    alternate = perform("alternate", paths=[src, src])
    with pdf.open(alternate) as d:
        assert [p.get_text().splitlines()[0] for p in d] == [
            f"Chapter {i}" for i in (1, 1, 2, 2, 3, 3)
        ]
    for kind, params, counts in [
        ("split-bookmarks", {}, [2, 1]),
        ("split-text", {"text": "Chapter"}, [1, 1, 1]),
        ("split-size", {"mb": 1}, [3]),
    ]:
        out = perform(kind, params)
        with zipfile.ZipFile(out) as z:
            parts = [pdf.open(stream=z.read(n), filetype="pdf") for n in z.namelist()]
            assert [len(p) for p in parts] == counts
            for p in parts:
                p.close()
    for k, opt, pages in [
        ("split-half", {}, 6),
        ("n-up", {"grid": "2 × 1"}, 2),
        ("resize", {"paper": "Letter"}, 3),
        ("crop", {}, 3),
        ("flip", {}, 3),
    ]:
        with pdf.open(perform(k, opt)) as d:
            assert len(d) == pages
            if k == "resize":
                assert d[0].rect.width == 612
            if k == "crop":
                assert d[0].rect.width == 364
            if k == "flip":
                pix = d[0].get_pixmap()
                assert pix.pixel(330, 110) == (255, 0, 0)
    with pdf.open(perform("grayscale")) as d:
        pixel = d[0].get_pixmap().pixel(60, 110)
        assert max(pixel) - min(pixel) < 5
    with pdf.open(perform("metadata", {"title": "Release", "author": "Ada"})) as d:
        assert d.metadata["title"] == "Release"
    with pdf.open(perform("bookmarks", {"entries": "1 Beginning\n3 Ending"})) as d:
        assert d.get_toc() == [[1, "Beginning", 1], [1, "Ending", 3]]
    assert perform("rename").name == "Chapter 1.pdf"
    damaged = root / "damaged.pdf"
    data = src.read_bytes()
    damaged.write_bytes(data[: data.rfind(b"startxref")])
    with pdf.open(perform("repair", paths=[damaged])) as d:
        assert len(d) == 3 and not d.is_repaired
    with pdf.open(
        perform("header-footer", {"header": "TEAM", "footer": "Sheet {page}/{pages}"})
    ) as d:
        assert "Sheet 2/3" in d[1].get_text()
    with pdf.open(perform("page-numbers", {"start": 41})) as d:
        assert "42" in d[1].get_text()
    with zipfile.ZipFile(
        perform("bates", {"prefix": "CASE-", "start": 8, "digits": 3}, [src, src])
    ) as z:
        with pdf.open(stream=z.read(z.namelist()[1]), filetype="pdf") as d:
            assert "CASE-011" in d[0].get_text()
    with zipfile.ZipFile(perform("extract-images")) as z:
        assert Image.open(io.BytesIO(z.read(z.namelist()[0]))).convert("RGB").getpixel(
            (3, 3)
        ) == (255, 0, 0)
    book = load_workbook(perform("tables-xlsx"))
    assert len(book.worksheets) == 3 and book.active["A2"].value == "North"
    with zipfile.ZipFile(perform("tables-csv")) as z:
        assert b"North,12" in z.read(z.namelist()[0])
    slides = Presentation(perform("slides"))
    assert len(slides.slides) == 3
    assert any(
        s.has_text_frame and "Chapter 1" in s.text for s in slides.slides[0].shapes
    )
    chain = perform(
        "workflow",
        {
            "steps": [
                {"tool": "grayscale", "params": {}},
                {"tool": "header-footer", "params": {"header": "CHAIN RESULT"}},
            ]
        },
    )
    with pdf.open(chain) as d:
        assert "CHAIN RESULT" in d[0].get_text()
    scan = root / "scan.pdf"
    im = Image.new("RGB", (1200, 420), "white")
    draw = ImageDraw.Draw(im)
    font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 60)
    for i in range(4):
        draw.text((40, 20 + i * 85), "SEARCHABLE PAPER REPORT", font=font, fill="black")
    im.rotate(3, fillcolor="white").save(scan, "PDF", resolution=150)
    for k in ("deskew", "ocr"):
        with pdf.open(perform(k, paths=[scan])) as d:
            assert "PAPER" in d[0].get_text().upper(), k
    assert tested == set(pdf_catalog.TOOLS), set(pdf_catalog.TOOLS) - tested
    print(f"All {len(tested)} advanced tools reopened and verified.", flush=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        run(Path(folder))
