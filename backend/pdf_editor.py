import base64
import io
import math
from urllib.parse import urlparse

import pymupdf as pdf
from PIL import Image, ImageDraw


def image_bytes(value):
    if not isinstance(value, str) or "," not in value:
        raise ValueError("Choose a PNG or JPEG image.")
    raw = base64.b64decode(value.split(",", 1)[1], validate=True)
    with Image.open(io.BytesIO(raw)) as im:
        if im.format not in ("PNG", "JPEG"):
            raise ValueError("Choose a PNG or JPEG image.")
        im.verify()
    return raw


def region(page, mark):
    values = mark.get("rect", [])
    if len(values) != 4 or not all(
        isinstance(v, (int, float)) and math.isfinite(v) and 0 <= v <= 1 for v in values
    ):
        raise ValueError("Draw a region inside the page.")
    r = pdf.Rect(values)
    if r.is_empty:
        raise ValueError("Draw a larger region.")
    box = page.rect
    return (
        pdf.Rect(
            r.x0 * box.width, r.y0 * box.height, r.x1 * box.width, r.y1 * box.height
        )
        * page.derotation_matrix
    )


def text_box(page, rect, text, size=14, font="helv", **kwargs):
    if not text.strip():
        raise ValueError("Enter the text for this edit.")
    size = max(4, min(144, float(size)))
    while size >= 4:
        shape = page.new_shape()
        if (
            shape.insert_textbox(rect, text, fontsize=size, fontname=font, **kwargs)
            >= 0
        ):
            shape.commit()
            return
        size -= 0.5
    raise ValueError("Text does not fit. Enlarge its box or shorten the text.")


def fields_at(page, r):
    return [w for w in page.widgets() or [] if not (w.rect & r).is_empty]


def edit(doc, marks, dest, report):
    reds = {}
    for index, mark in enumerate(marks):
        p = int(mark.get("page", 0)) - 1
        if not 0 <= p < len(doc):
            raise ValueError("Choose an existing page.")
        page = doc[p]
        r = region(page, mark)
        k = mark.get("kind")
        text = mark.get("text", "")
        if k == "redact":
            reds.setdefault(p, []).append(mark)
        elif k in ("text", "replace", "signature"):
            if k == "replace":
                page.add_redact_annot(r, fill=False)
                page.apply_redactions(images=0, graphics=0, text=0)
            text_box(
                page,
                r,
                text,
                mark.get("size", 14),
                "tiit" if k == "signature" else "helv",
            )
        elif k == "image":
            page.insert_image(
                r, stream=image_bytes(mark.get("image")), keep_proportion=True
            )
        elif k == "link":
            if urlparse(text).scheme not in ("https", "http", "mailto"):
                raise ValueError("Enter an HTTP, HTTPS, or email link.")
            page.insert_link({"kind": pdf.LINK_URI, "from": r, "uri": text})
        elif k == "rectangle":
            page.draw_rect(r, color=(0.14, 0.36, 0.24), width=2)
        elif k == "ellipse":
            page.draw_oval(r, color=(0.14, 0.36, 0.24), width=2)
        elif k == "highlight":
            page.add_highlight_annot(r)
        elif k == "strikeout":
            page.add_strikeout_annot(r)
        elif k == "note":
            page.add_text_annot(r.tl, text)
        elif k in ("field", "checkbox"):
            if not text.strip():
                raise ValueError("Name the form field.")
            if any(w.field_name == text for pg in doc for w in pg.widgets() or []):
                raise ValueError("Give each new field a unique name.")
            w = pdf.Widget()
            w.field_name = text
            w.rect = r
            w.field_type = (
                pdf.PDF_WIDGET_TYPE_CHECKBOX
                if k == "checkbox"
                else pdf.PDF_WIDGET_TYPE_TEXT
            )
            w.border_width = 1
            w.border_color = (0.3, 0.4, 0.3)
            page.add_widget(w)
        elif k in ("fill", "check"):
            matches = fields_at(page, r)
            if len(matches) != 1:
                raise ValueError("Select exactly one existing form field.")
            w = matches[0]
            if k == "check":
                if w.field_type != pdf.PDF_WIDGET_TYPE_CHECKBOX:
                    raise ValueError("Select a checkbox field.")
                w.field_value = w.on_state() if text != "Off" else "Off"
            else:
                if w.field_type != pdf.PDF_WIDGET_TYPE_TEXT:
                    raise ValueError("Select a text field.")
                w.field_value = text
            w.update()
        else:
            raise ValueError("Unknown page edit.")
        report("Applying edits", (index + 1) * 90 / len(marks))
    if not reds:
        doc.save(dest, garbage=4, deflate=True)
        return
    # Rebuild exclusively from visible pixels. Hidden streams, original images,
    # metadata, attachments and incremental revisions cannot enter this export.
    with pdf.open() as clean:
        for n, page in enumerate(doc):
            pix = page.get_pixmap(dpi=150, alpha=False)
            pixels = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            draw = ImageDraw.Draw(pixels)
            for mark in reds.get(n, []):
                x0, y0, x1, y1 = mark["rect"]
                draw.rectangle(
                    (
                        math.floor(x0 * pix.width),
                        math.floor(y0 * pix.height),
                        math.ceil(x1 * pix.width),
                        math.ceil(y1 * pix.height),
                    ),
                    fill="black",
                )
            data = io.BytesIO()
            pixels.save(data, format="PNG")
            new = clean.new_page(width=page.rect.width, height=page.rect.height)
            new.insert_image(new.rect, stream=data.getvalue())
            report("Erasing redacted content", 90 + (n + 1) * 9 / len(doc))
        clean.save(dest, garbage=4, deflate=True)
