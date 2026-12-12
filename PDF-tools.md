# PDF tools in MultThaeVerter

Open **PDF tools** and choose an operation. Page edits use the rendered page as their coordinate system. Drag a box, add the edit, apply the edits, and start the conversion. Inputs and outputs are independent files.

The rows below map the public Sejda web tools to their local equivalents and describe how to check the export. [Sejda tool catalog](https://www.sejda.com/)

| Web tool | MultThaeVerter equivalent | Export check |
|---|---|---|
| Merge | Merge PDFs, including uploaded images | Combine two PDFs and an image and inspect their order. |
| Alternate & Mix | Alternate and mix pages | Interleave two documents and retain trailing pages from the longer one. |
| Organize | Reorder pages | Enter 3,1,2 and check the page markers. |
| Extract Pages | Extract pages | Export only page two. |
| Split by pages | Split by range | Enter 1-2,3 and reopen the two parts in the ZIP. |
| Split by bookmarks | Split by bookmarks | Split at first-level bookmarks and verify chapter boundaries. |
| Split in half | Split pages in half | Divide each spread into two half-width pages. |
| Split by size | Split by file size | Inspect the unzipped PDFs. Each must fit the selected size. A single oversize page produces an error. |
| Split by text | Split by text | Split at a marker or when a chosen text line changes. |
| Edit | Edit text and annotate | Replace a text region, insert text or an image, and reopen a link or annotation. |
| Fill & Sign | Fill and sign | Fill a text field, set a checkbox, and place a typed, drawn, or uploaded signature. |
| Create Forms | Create form fields | Create named text fields and checkboxes and fill them in a second pass. |
| Delete Pages | Delete pages | Remove page two from a three-page file. |
| Compress | Compress PDF | Compare byte counts and reopen the smaller result. |
| Protect | Protect with password | Require a password to open an AES-encrypted export with selected permissions. |
| Unlock | Unlock with password | Supply a valid document password and reopen the exported copy. |
| Watermark | Watermark | Add text or an image to each page. |
| Flatten | Flatten forms and annotations | Verify that filled values are visible and the interactive fields are gone. |
| Redact | Permanently redact | Inspect the flattened export, embedded pixels and text streams. Selected areas are erased and original source objects are discarded. |
| PDF to Excel | PDF tables to Excel or CSV | Read a detected table from an XLSX sheet or a per-table CSV in a ZIP. |
| PDF to JPG | Export PDF | Export selected pages to JPG, PNG, TIFF, or another listed image format. |
| PDF to PowerPoint | PDF to PowerPoint | Open the PPTX, check slide order, and select exported text. Complex fonts and layout can differ. |
| PDF to Text | Export PDF → TXT | Read selectable text in page order. OCR is available for scans. |
| PDF to Word | Export PDF → DOCX | Open editable paragraphs in Word or LibreOffice. |
| HTML to PDF | Documents & e-books → PDF | Upload HTML or import a public web page. URL import retains text and tables and omits external assets and scripts. |
| JPG to PDF | Images → PDF, or PDF tools → Merge PDFs | Check the image dimensions and the order of merged images. |
| Word to PDF | Documents & e-books → PDF | Reopen a DOC or DOCX export and check layout. |
| Bates Numbering | Bates numbering | Check continuous, prefixed numbers across the files in the ZIP. |
| Create Bookmarks | Create bookmarks | Enter page numbers and titles, then inspect the saved outline. |
| Crop | Crop margins | Inspect the new page boxes and visible margins. |
| Edit Metadata | Edit metadata | Inspect author, subject, keywords, and title in the reopened PDF. |
| Extract Images | Extract embedded images | Open the extracted raster assets independently of the PDF. |
| Flip | Mirror pages | Verify that a known mark moves to the opposite side. |
| Grayscale | Convert to grayscale | Sample formerly colored pixels and compare their RGB components. |
| Header & Footer | Headers and footers | Check that {page} and {pages} expand correctly in the output. |
| N-up | Print multiple pages per sheet | Check sheet count and reading order for the selected grid. |
| Page Numbers | Page numbers | Select a starting number and check subsequent pages. |
| Rename | Rename from page text | Check the downloaded filename against the chosen page and line. |
| Repair | Repair PDF | Open a repairable document with a damaged cross-reference trailer and save a readable copy. |
| Resize | Resize pages | Inspect the new paper dimensions and margin. |
| Rotate | Rotate pages | Confirm that only selected pages were turned. |
| Remove annotations | Remove annotations | Reopen a previously annotated PDF and inspect the annotation list. |
| Deskew | Deskew scans | Inspect the straightened scan and its recognized text. |
| OCR | OCR searchable PDF | Search for a word from the original scan. The bundled language is English. |
| Workflows | Saved workflows | Save an ordered chain locally in the browser, reload it, and run it on a second file. |

The engine acceptance suite checks all 33 additional operations, including redaction of underlying image pixels, form values after flattening, editable PowerPoint text, and extracted tables. Run it from the project folder with the verification command in the README.
