# Third-party components

MultThaeVerter’s application code is licensed under the [GNU AGPL version 3](LICENSE). Dependencies retain their upstream licenses. The build instructions install components from npm, PyPI and Debian.

| Component | Use | Upstream license information |
|---|---|---|
| React, React DOM, Scheduler | Web workspaces | [MIT](https://github.com/facebook/react/blob/main/LICENSE) |
| Lucide | Icons | [ISC and Feather MIT notices](https://lucide.dev/license) |
| PDF.js | Page rendering | [Apache-2.0](https://github.com/mozilla/pdf.js/blob/master/LICENSE) |
| pdf-lib, standard-fonts, UPNG | Browser PDF processing | [MIT](https://github.com/Hopding/pdf-lib/blob/master/LICENSE.md) |
| fflate and pako | Archive and compression code | [fflate MIT](https://github.com/101arrowz/fflate/blob/master/LICENSE), [pako MIT and zlib](https://github.com/nodeca/pako) |
| tslib | TypeScript runtime helpers | [0BSD](https://github.com/microsoft/tslib/blob/main/LICENSE.txt) |
| FastAPI, Uvicorn, python-multipart | Local HTTP API | [FastAPI MIT](https://github.com/fastapi/fastapi), [Uvicorn BSD-3-Clause](https://github.com/encode/uvicorn), [python-multipart Apache-2.0](https://github.com/Kludex/python-multipart) |
| FFmpeg/ffprobe, yt-dlp | Media conversion and retrieval | [FFmpeg configuration-dependent terms](https://ffmpeg.org/legal.html), [yt-dlp Unlicense and bundled components](https://github.com/yt-dlp/yt-dlp#licensing) |
| ImageMagick, LibRaw, librsvg, libheif | Images and camera RAW | [ImageMagick License](https://imagemagick.org/license/), [LibRaw LGPL/CDDL](https://www.libraw.org/about), [librsvg LGPL](https://gitlab.gnome.org/GNOME/librsvg), [libheif LGPL and codec plugins](https://github.com/strukturag/libheif) |
| Pillow | RAW preview, color profiles and cropping | [MIT-CMU and bundled libraries](https://github.com/python-pillow/Pillow/blob/main/LICENSE) |
| LibreOffice, Pandoc, calibre | Documents, spreadsheets, presentations and e-books | [LibreOffice licenses](https://www.libreoffice.org/about-us/licenses/), [Pandoc GPL](https://github.com/jgm/pandoc), [calibre GPL](https://calibre-ebook.com/about) |
| python-docx, python-pptx, openpyxl | Office data handling | [python-docx MIT](https://github.com/python-openxml/python-docx), [python-pptx MIT](https://github.com/scanny/python-pptx), [openpyxl MIT](https://openpyxl.readthedocs.io/) |
| pikepdf, PyMuPDF, Ghostscript | PDF page operations, rendering and compression | [pikepdf MPL-2.0](https://github.com/pikepdf/pikepdf), [PyMuPDF AGPL](https://pymupdf.readthedocs.io/en/latest/about.html#license-and-copyright), [Ghostscript AGPL](https://www.ghostscript.com/releases/gsdnld.html) |
| Tesseract and OCRmyPDF | Searchable scans | [Tesseract Apache-2.0](https://github.com/tesseract-ocr/tesseract), [OCRmyPDF MPL-2.0](https://github.com/ocrmypdf/OCRmyPDF) |

The browser builds include a `third-party-licenses.txt` asset containing the installed runtime packages’ notices. The pinned npm dependency tree is in `package-lock.json`. The Docker image also includes Debian copyright files under `/usr/share/doc/<package>/copyright` and Python distribution metadata under `site-packages`. Consult the notices for the actual installed versions, codecs and fonts when redistributing an image.
