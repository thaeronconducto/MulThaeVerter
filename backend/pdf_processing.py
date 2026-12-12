"""Local PDF editing, processing, and export engines."""

import csv
import io
import math
import re
import secrets
import shutil
import zipfile
from contextlib import ExitStack

import pikepdf
import pymupdf as pdf
from openpyxl import Workbook
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.util import Pt

from . import pdf_catalog, pdf_editor
from .inspectors import command


def positive(value, label):
    number = int(value)
    if number < 1:
        raise ValueError(f"{label} must be positive.")
    return number


def clean_name(text):
    return re.sub(r"[^\w .()-]+", "_", text).strip(" .")[:90] or "document"


def subset(doc, indices):
    result = pdf.open()
    for i in indices:
        result.insert_pdf(doc, from_page=i, to_page=i)
    return result


def split_output(doc, dest, kind, opt):
    cuts = {0, len(doc)}
    if kind == "split-bookmarks":
        level = positive(opt["level"], "Bookmark level")
        cuts.update(
            row[2] - 1
            for row in doc.get_toc()
            if row[0] == level and 1 <= row[2] <= len(doc)
        )
        if len(cuts) == 2 and not any(
            r[0] == level and r[2] == 1 for r in doc.get_toc()
        ):
            raise ValueError("This PDF has no bookmarks at that level.")
    elif kind == "split-text":
        marker = opt["text"].strip()
        if opt.get("mode") == "Line changes":
            line = positive(opt.get("line", 1), "Line") - 1
            previous = None
            for i, page in enumerate(doc):
                lines = page.get_text(sort=True).splitlines()
                current = lines[line].strip() if line < len(lines) else ""
                if current != previous:
                    cuts.add(i)
                previous = current
        else:
            if not marker:
                raise ValueError("Enter the text that starts a new part.")
            matches = [
                i
                for i, pg in enumerate(doc)
                if marker.casefold() in pg.get_text().casefold()
            ]
            if not matches:
                raise ValueError("The text was not found on any page.")
            cuts.update(matches)
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
        if kind == "split-size":
            limit = float(opt["mb"]) * 1e6
            if not math.isfinite(limit) or limit <= 0:
                raise ValueError("Enter a positive file size.")
            start = 0
            while start < len(doc):
                low, high = start + 1, len(doc)
                best = None
                while low <= high:
                    end = (low + high) // 2
                    with subset(doc, range(start, end)) as part:
                        data = part.tobytes(garbage=4, deflate=True)
                    if len(data) <= limit:
                        best = (end, data)
                        low = end + 1
                    else:
                        high = end - 1
                if not best:
                    raise ValueError(
                        f"Page {start + 1} alone exceeds the file-size limit."
                    )
                z.writestr(f"pages-{start + 1}-{best[0]}.pdf", best[1])
                start = best[0]
        else:
            boundaries = sorted(cuts)
            for start, end in zip(boundaries, boundaries[1:]):
                with subset(doc, range(start, end)) as part:
                    z.writestr(
                        f"pages-{start + 1}-{end}.pdf",
                        part.tobytes(garbage=4, deflate=True),
                    )
    return dest


def table_export(doc, dest, kind, report):
    book = Workbook()
    book.remove(book.active)
    tables = []
    for n, page in enumerate(doc):
        found = page.find_tables().tables
        if not found:
            found = page.find_tables(strategy="text").tables
        for index, table in enumerate(found, 1):
            rows = table.extract()
            if not rows:
                continue
            title = f"Page {n + 1} Table {index}"
            sheet = book.create_sheet(title)
            for row in rows:
                sheet.append(row)
                for cell in sheet[sheet.max_row]:
                    if cell.data_type == "f":
                        cell.data_type = "s"
            tables.append((title, rows))
        report("Extracting tables", (n + 1) * 99 / len(doc))
    if not tables:
        raise ValueError("No tables were detected. Scanned tables may need OCR first.")
    if kind == "tables-xlsx":
        book.save(dest)
    else:
        with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
            for title, rows in tables:
                text = io.StringIO(newline="")
                csv.writer(text).writerows(rows)
                z.writestr(title + ".csv", text.getvalue().encode("utf-8-sig"))
    return dest


def slides(doc, dest, report):
    deck = Presentation()
    first = doc[0].rect
    ratio = min(1, 4000 / max(first.width, first.height))
    sw, sh = first.width * ratio, first.height * ratio
    deck.slide_width = Pt(sw)
    deck.slide_height = Pt(sh)
    for i, page in enumerate(doc):
        page.remove_rotation()
        spans = [
            s
            for b in page.get_text("dict")["blocks"]
            for line in b.get("lines", [])
            for s in line["spans"]
            if s["text"].strip()
        ]
        scale = min(sw / page.rect.width, sh / page.rect.height)
        ox = (sw - page.rect.width * scale) / 2
        oy = (sh - page.rect.height * scale) / 2
        for s in spans:
            page.add_redact_annot(s["bbox"], fill=False)
        if spans:
            page.apply_redactions(images=0, graphics=0, text=0)
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        pix = page.get_pixmap(dpi=120)
        slide.shapes.add_picture(
            io.BytesIO(pix.tobytes("png")),
            Pt(ox),
            Pt(oy),
            Pt(page.rect.width * scale),
            Pt(page.rect.height * scale),
        )
        for s in spans:
            rect = pdf.Rect(s["bbox"])
            box = slide.shapes.add_textbox(
                Pt(ox + rect.x0 * scale),
                Pt(oy + rect.y0 * scale),
                Pt((rect.width + 2) * scale),
                Pt((rect.height + 2) * scale),
            )
            tf = box.text_frame
            tf.word_wrap = False
            tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
            run = tf.paragraphs[0].add_run()
            run.text = s["text"]
            run.font.name = s["font"].split("+")[-1]
            run.font.size = Pt(max(1, s["size"] * scale))
            run.font.bold = bool(s["flags"] & 16)
            run.font.italic = bool(s["flags"] & 2)
            run.font.color.rgb = RGBColor.from_string(f"{s['color'] & 0xFFFFFF:06X}")
        report("Building slides", (i + 1) * 99 / len(doc))
    deck.save(dest)
    return dest


def images(doc, dest):
    seen = set()
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
        for n, page in enumerate(doc, 1):
            for info in page.get_images(full=True):
                xref = info[0]
                if xref in seen:
                    continue
                data = doc.extract_image(xref)
                if data:
                    z.writestr(f"page-{n}-image-{xref}." + data["ext"], data["image"])
                    seen.add(xref)
    if not seen:
        raise ValueError("No embedded raster images were found.")
    return dest


def layout(doc, dest, kind, opt, report):
    doc.bake()
    if kind == "crop":
        margins = [float(opt[k]) for k in ("left", "top", "right", "bottom")]
        if min(margins) < 0:
            raise ValueError("Margins must be zero or positive.")
        for page in doc:
            page.remove_rotation()
            r = page.cropbox
            box = pdf.Rect(
                r.x0 + margins[0],
                r.y0 + margins[1],
                r.x1 - margins[2],
                r.y1 - margins[3],
            )
            if box.is_empty:
                raise ValueError("Margins remove the whole page.")
            page.set_cropbox(box)
        doc.save(dest, garbage=4, deflate=True)
        return dest
    with pdf.open() as out:
        for i, page in enumerate(doc):
            page.remove_rotation()
            r = page.rect
            if kind == "split-half":
                if opt["direction"] == "Left and right":
                    clips = [
                        pdf.Rect(0, 0, r.width / 2, r.height),
                        pdf.Rect(r.width / 2, 0, r.width, r.height),
                    ]
                else:
                    clips = [
                        pdf.Rect(0, 0, r.width, r.height / 2),
                        pdf.Rect(0, r.height / 2, r.width, r.height),
                    ]
                for clip in clips:
                    new = out.new_page(width=clip.width, height=clip.height)
                    new.show_pdf_page(new.rect, doc, i, clip=clip)
            elif kind == "n-up":
                cols, rows = map(int, opt["grid"].split(" × "))
                pos = i % (cols * rows)
                if pos == 0:
                    new = out.new_page(
                        width=842 if cols > rows else 595,
                        height=595 if cols > rows else 842,
                    )
                else:
                    new = out[-1]
                w = new.rect.width / cols
                h = new.rect.height / rows
                x = pos % cols * w
                y = pos // cols * h
                new.show_pdf_page(pdf.Rect(x, y, x + w, y + h), doc, i)
            elif kind == "resize":
                w, h = pdf.paper_size(opt["paper"].lower())
                m = float(opt["margin"])
                if m < 0 or m * 2 >= min(w, h):
                    raise ValueError("Choose a margin inside the new sheet.")
                new = out.new_page(width=w, height=h)
                new.show_pdf_page(pdf.Rect(m, m, w - m, h - m), doc, i)
            elif kind == "flip":
                new = out.new_page(width=r.width, height=r.height)
                new.show_pdf_page(new.rect, doc, i)
                content = new.get_contents()[0]
                matrix = (
                    f"-1 0 0 1 {r.width} 0"
                    if opt["direction"] == "Horizontal"
                    else f"1 0 0 -1 0 {r.height}"
                )
                out.update_stream(
                    content,
                    b"q "
                    + matrix.encode()
                    + b" cm\n"
                    + out.xref_stream(content)
                    + b"\nQ",
                )
            report("Laying out pages", (i + 1) * 99 / len(doc))
        out.save(dest, garbage=4, deflate=True)
    return dest


def label_pages(doc, opt, kind, start=1):
    for i, page in enumerate(doc):
        page.remove_rotation()
        r = page.rect
        header, footer = "", ""
        if kind == "page-numbers":
            value = str(int(opt["start"]) + i)
            if opt["position"] == "Header":
                header = value
            else:
                footer = value
        elif kind == "bates":
            footer = opt["prefix"] + str(start + i).zfill(
                min(24, positive(opt["digits"], "Digits"))
            )
        else:
            header, footer = opt["header"], opt["footer"]
        for text, top in [(header, True), (footer, False)]:
            if text:
                text = text.replace("{page}", str(i + 1)).replace(
                    "{pages}", str(len(doc))
                )
                box = pdf.Rect(
                    4,
                    2 if top else r.height - 28,
                    r.width - 4,
                    28 if top else r.height - 2,
                )
                pdf_editor.text_box(page, box, text, 10, align=1)


def multi(srcs, dest, kind, opt):
    if kind == "alternate":
        with ExitStack() as stack, pdf.open() as out:
            docs = [stack.enter_context(pdf.open(s)) for s in srcs]
            for i in range(max(len(d) for d in docs)):
                for doc in docs:
                    if i < len(doc):
                        out.insert_pdf(doc, from_page=i, to_page=i)
            out.save(dest, garbage=4, deflate=True)
    else:
        start = positive(opt["start"], "Starting number")
        with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
            for i, src in enumerate(srcs, 1):
                with pdf.open(src) as doc:
                    label_pages(doc, opt, kind, start)
                    z.writestr(
                        f"{i:03}-{clean_name(opt['names'][i - 1])}.pdf",
                        doc.tobytes(garbage=4, deflate=True),
                    )
                    start += len(doc)
    return dest


def process(srcs, dest, kind, given, report, password=""):
    pdf_catalog.validate(kind, given)
    opt = pdf_catalog.options(kind, given)
    src = srcs[0]
    if kind in pdf_catalog.MULTI:
        return multi(srcs, dest, kind, opt)
    if kind == "workflow":
        current = src
        for i, step in enumerate(opt["steps"], 1):
            folder = dest.parent / f"workflow-{i}"
            folder.mkdir()
            current = process(
                [current],
                folder / "step.pdf",
                step["tool"],
                step.get("params", {}),
                lambda stage, p: report(f"Step {i}: {stage}", p),
            )
        shutil.copyfile(current, dest)
        return dest
    if kind == "protect":
        if not password:
            raise ValueError("Enter a nonempty PDF password.")
        mode = opt["permissions"]
        permissions = pikepdf.Permissions(
            extract=mode == "All",
            modify_annotation=mode == "All",
            modify_assembly=mode == "All",
            modify_form=mode == "All",
            modify_other=mode == "All",
            print_lowres=mode != "View only",
            print_highres=mode != "View only",
        )
        with pikepdf.open(src) as doc:
            doc.save(
                dest,
                encryption=pikepdf.Encryption(
                    owner=secrets.token_hex(24), user=password, R=6, allow=permissions
                ),
            )
        return dest
    if kind == "unlock":
        if not password:
            raise ValueError("Enter the document password.")
        try:
            with pikepdf.open(src, password=password) as doc:
                if not doc.is_encrypted or not (
                    doc.owner_password_matched or doc.user_password_matched
                ):
                    raise ValueError("The password did not unlock this document.")
                doc.save(dest, encryption=False)
        except pikepdf.PasswordError as exc:
            raise ValueError("Incorrect PDF password.") from exc
        return dest
    if kind == "ocr" or kind == "deskew":
        flags = ["--force-ocr", "--deskew"] if kind == "deskew" else ["--skip-text"]
        command(
            [
                "ocrmypdf",
                "--jobs",
                "1",
                "--output-type",
                "pdf",
                "--optimize",
                "0",
                *flags,
                src,
                dest,
            ],
            timeout=3600,
        )
        return dest
    if kind == "grayscale":
        command(
            [
                "gs",
                "-dSAFER",
                "-dBATCH",
                "-dNOPAUSE",
                "-sDEVICE=pdfwrite",
                "-sColorConversionStrategy=Gray",
                "-sOutputFile=" + str(dest),
                src,
            ]
        )
        return dest
    with pdf.open(src) as doc:
        if kind in pdf_catalog.EDIT:
            pdf_editor.edit(doc, opt["marks"], dest, report)
            return dest
        if kind in ("split-size", "split-text", "split-bookmarks"):
            return split_output(doc, dest, kind, opt)
        if kind in ("split-half", "n-up", "crop", "flip", "resize"):
            return layout(doc, dest, kind, opt, report)
        if kind.startswith("tables-"):
            return table_export(doc, dest, kind, report)
        if kind == "slides":
            return slides(doc, dest, report)
        if kind == "extract-images":
            return images(doc, dest)
        if kind == "metadata":
            doc.set_metadata(
                {
                    **doc.metadata,
                    **{
                        k: str(opt[k])
                        for k in ("title", "author", "subject", "keywords")
                    },
                }
            )
        elif kind == "bookmarks":
            toc = []
            for row in opt["entries"].splitlines():
                if not row.strip():
                    continue
                parts = row.strip().split(maxsplit=1)
                if (
                    len(parts) != 2
                    or not parts[0].isdigit()
                    or not 1 <= int(parts[0]) <= len(doc)
                ):
                    raise ValueError(
                        "Enter a valid page number and title on each line."
                    )
                toc.append([1, parts[1], int(parts[0])])
            doc.set_toc(toc)
        elif kind == "flatten":
            doc.bake()
        elif kind == "remove-annotations":
            for page in doc:
                for a in list(page.annots() or []):
                    page.delete_annot(a)
        elif kind == "watermark":
            stamp = pdf_editor.image_bytes(opt["stamp"]) if opt["stamp"] else None
            for page in doc:
                page.remove_rotation()
                w, h = page.rect.width, page.rect.height
                box = pdf.Rect(0.15 * w, 0.41 * h, 0.85 * w, 0.59 * h)
                if stamp:
                    page.insert_image(box, stream=stamp)
                else:
                    pdf_editor.text_box(
                        page,
                        box,
                        opt["text"],
                        38,
                        color=(0.45, 0.45, 0.45),
                        fill_opacity=0.4,
                        align=1,
                    )
        elif kind in ("page-numbers", "header-footer"):
            label_pages(doc, opt, kind)
        elif kind == "rename":
            page = positive(opt["page"], "Page number")
            line = positive(opt["line"], "Line number")
            if page > len(doc):
                raise ValueError("Page is outside the PDF.")
            lines = [
                s.strip()
                for s in doc[page - 1].get_text(sort=True).splitlines()
                if s.strip()
            ]
            if line > len(lines):
                raise ValueError("This text line was not found on the selected page.")
            dest = dest.with_name(clean_name(lines[line - 1]) + ".pdf")
        elif kind != "repair":
            raise ValueError("Unknown PDF operation.")
        doc.save(dest, garbage=4, deflate=True)
    return dest
