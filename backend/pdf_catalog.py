"""Fields shared by the PDF workbench, workflow builder and queue validator."""


def field(key, label, default="", options=None, kind="text"):
    return dict(key=key, label=label, default=default, options=options, kind=kind)


def tool(label, group, fields=(), target="pdf", **extras):
    return dict(label=label, group=group, fields=list(fields), target=target, **extras)


EDIT = ("edit", "fill-sign", "create-form", "redact")
MULTI = ("alternate", "bates")
TOOLS = {
    "edit": tool("Edit text and annotate", "Edit & sign", editor=True),
    "fill-sign": tool("Fill and sign", "Edit & sign", editor=True),
    "create-form": tool("Create form fields", "Edit & sign", editor=True),
    "redact": tool(
        "Permanently redact",
        "Security",
        editor=True,
        help="Select areas to remove. The exported PDF contains flattened page images, with the selected pixels erased.",
    ),
    "protect": tool(
        "Protect with password",
        "Security",
        [
            field("password", "New password", kind="password"),
            field(
                "permissions", "Permissions", "All", ["All", "Print only", "View only"]
            ),
        ],
    ),
    "unlock": tool(
        "Unlock with password",
        "Security",
        [field("password", "Document password", kind="password")],
    ),
    "flatten": tool("Flatten forms and annotations", "Security"),
    "watermark": tool(
        "Watermark",
        "Security",
        [
            field("text", "Watermark text", "DRAFT"),
            field("stamp", "Or choose a watermark image", kind="image"),
        ],
    ),
    "remove-annotations": tool("Remove annotations", "Edit & sign"),
    "alternate": tool("Alternate and mix pages", "Organize", multiple=True),
    "split-bookmarks": tool(
        "Split by bookmarks",
        "Split",
        [field("level", "Bookmark level", 1, kind="number")],
        target="zip",
    ),
    "split-half": tool(
        "Split pages in half",
        "Split",
        [
            field(
                "direction",
                "Cut",
                "Left and right",
                ["Left and right", "Top and bottom"],
            )
        ],
    ),
    "split-size": tool(
        "Split by file size",
        "Split",
        [field("mb", "Maximum MB per file", 2, kind="decimal")],
        target="zip",
    ),
    "split-text": tool(
        "Split by text",
        "Split",
        [
            field(
                "mode",
                "Start a new part when",
                "Contains text",
                ["Contains text", "Line changes"],
            ),
            field("text", "Marker text", "Chapter"),
            field("line", "Line to compare", 1, kind="number"),
        ],
        target="zip",
    ),
    "tables-xlsx": tool("PDF tables to Excel", "Export", target="xlsx"),
    "tables-csv": tool(
        "PDF tables to CSV",
        "Export",
        target="zip",
        help="One CSV file per detected table.",
    ),
    "slides": tool(
        "PDF to PowerPoint",
        "Export",
        target="pptx",
        help="One slide per page. Selectable text is exported as editable text boxes.",
    ),
    "extract-images": tool("Extract embedded images", "Export", target="zip"),
    "bookmarks": tool(
        "Create bookmarks",
        "Document",
        [
            field(
                "entries",
                "One bookmark per line: page number and title",
                "1 Introduction",
                kind="textarea",
            )
        ],
    ),
    "metadata": tool(
        "Edit metadata",
        "Document",
        [
            field("title", "Title"),
            field("author", "Author"),
            field("subject", "Subject"),
            field("keywords", "Keywords"),
        ],
    ),
    "rename": tool(
        "Rename from page text",
        "Document",
        [
            field("page", "Read from page", 1, kind="number"),
            field("line", "Text line", 1, kind="number"),
        ],
    ),
    "repair": tool("Repair PDF", "Document"),
    "crop": tool(
        "Crop margins",
        "Page layout",
        [
            field(k, k.capitalize() + " (pt)", 18, kind="decimal")
            for k in ("left", "top", "right", "bottom")
        ],
    ),
    "resize": tool(
        "Resize pages",
        "Page layout",
        [
            field("paper", "Paper size", "A4", ["A4", "A3", "Letter", "Legal"]),
            field("margin", "Margin (pt)", 18, kind="decimal"),
        ],
    ),
    "flip": tool(
        "Mirror pages",
        "Page layout",
        [field("direction", "Direction", "Horizontal", ["Horizontal", "Vertical"])],
    ),
    "grayscale": tool("Convert to grayscale", "Page layout"),
    "n-up": tool(
        "Print multiple pages per sheet",
        "Page layout",
        [field("grid", "Layout", "2 × 1", ["2 × 1", "2 × 2", "3 × 2", "3 × 3"])],
    ),
    "page-numbers": tool(
        "Page numbers",
        "Document",
        [
            field("start", "Starting number", 1, kind="number"),
            field("position", "Position", "Footer", ["Header", "Footer"]),
        ],
    ),
    "header-footer": tool(
        "Headers and footers",
        "Document",
        [
            field("header", "Header"),
            field("footer", "Footer", "Page {page} of {pages}"),
        ],
    ),
    "bates": tool(
        "Bates numbering",
        "Document",
        [
            field("prefix", "Prefix", "DOC-"),
            field("start", "Starting number", 1, kind="number"),
            field("digits", "Minimum digits", 6, kind="number"),
        ],
        target="zip",
        multiple=True,
    ),
    "deskew": tool("Deskew scans", "Scans"),
    "ocr": tool(
        "OCR searchable PDF",
        "Scans",
        help="Recognizes English text in scans and preserves existing text pages.",
    ),
    "workflow": tool("Saved workflows", "Automate", workflow=True),
}
CHAIN = [
    k
    for k, v in TOOLS.items()
    if v["target"] == "pdf"
    and k not in (*EDIT, *MULTI, "protect", "unlock", "workflow", "rename")
]


def validate(kind, params):
    if kind not in TOOLS:
        raise ValueError("Unknown PDF tool.")
    for f in TOOLS[kind]["fields"]:
        value = params.get(f["key"], f["default"])
        if f["options"] and value not in f["options"]:
            raise ValueError("Choose a valid " + f["label"].lower() + ".")
    if kind in EDIT and not params.get("marks"):
        raise ValueError("Place at least one edit on the page preview.")
    if kind == "workflow":
        steps = params.get("steps", [])
        if not 1 <= len(steps) <= 30:
            raise ValueError("Choose between one and 30 workflow steps.")
        for step in steps:
            if step.get("tool") not in CHAIN:
                raise ValueError("This tool cannot be chained.")
            validate(step["tool"], step.get("params", {}))


def options(kind, supplied):
    return {**{f["key"]: f["default"] for f in TOOLS[kind]["fields"]}, **supplied}
