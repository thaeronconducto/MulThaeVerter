# MultThaeVerter

Convert files in your browser or run the full converter on your Mac.

[Open the browser edition](https://thaeronconducto.github.io/MulThaeVerter/)

| Edition | What it handles | Where files are processed |
|---|---|---|
| Browser | Static JPG, PNG and WebP conversion, crop, resize and quality adjustment. PDF merge, split, rotate and reorder with page previews. | In the current tab. Download results before refreshing or closing it. |
| Full local | Media, YouTube, RAW photos, batch document and e-book conversion, OCR and the complete PDF workbench. | Docker on your computer. The persistent queue is available at the loopback address below. |

## Open the workspace

Start Docker Desktop, then run this command from the project directory.

```sh
docker compose up --build -d
```

Open [MultThaeVerter](http://127.0.0.1:8765/). Wait for **Engine online**, choose files or preview YouTube links, and select **Start conversion**. Use the settings button beside a source to override the batch settings or preview PDF pages. For a PDF merge, add at least two PDFs and set their order before starting.

```sh
docker compose logs -f worker
docker compose stop
```

Docker keeps the queue and its files in the project’s named volume. Completed, failed, and interrupted jobs expire after 24 hours. **Delete now** removes an output immediately and releases inputs once no job references them. Cancelling a running job stops its encoder processes. Restarting the worker makes interrupted jobs available to retry.

## Conversion behavior

For a camera RAW photo, choose **Images**, add the file, and click **Prepare for Canva** beside its name. Choose **Full photo** for a full-resolution sRGB PNG, or **4:5 close-up** and click the subject to center the frame. The displayed dimensions are the actual source pixels in the export. Apply the framing and select **Start conversion**.

- YouTube links require internet access. Preview individual videos or a playlist, deselect unwanted entries, and submit the selection. Multiple outputs from one source share a downloaded copy. YouTube may require sign-in or decline retrieval. The app reports that response, and file upload remains available for local copies.
- MP3 and AAC-in-M4A support 128, 192, 256, and 320 kbps. WAV uses 48 kHz, 16-bit stereo PCM. Video exports preserve aspect ratio and cap the shorter dimension at the selected resolution.
- Image exports include JPG, PNG, WebP, AVIF, GIF, HEIC, BMP, TIFF, ICO, and PDF. JPEG, HEIF, and TIF filename aliases are recognized. SVG renders to pixels, PSD uses the composite, and camera RAW is developed using LibRaw. Static outputs use the first frame. GIF, WebP, APNG, and AVIF can retain animation.
- Office files use LibreOffice, markup uses Pandoc, and DRM-free e-books use calibre. Workbook-to-CSV/TSV creates one file per sheet, bundled into a ZIP when necessary. PDF-to-DOCX exports selectable text as editable paragraphs. Complex layouts can change. For scans, run **PDF tools → OCR searchable PDF** first.
- The core PDF toolkit supports merging, splitting, extracting, reordering, rotating, deleting, compressing, and converting images to and from PDF. Commas separate split groups. For example, `1-3,4,5-7` creates three documents. An empty range splits into individual pages.
- The queue displays measured progress for download bytes, encoded time, and completed pages. Other engines report their current stage. Audio estimates use the selected bitrate or PCM layout. During longer variable-bitrate video encodes, the queue also projects a size range based on recent encoded bytes per second. Scene changes can shift the range. Verified outputs show actual sizes. Compression retains the original if it is already as small as the result.

## Development and verification

To run the browser edition on its own, use Node.js 22 and run `npm ci`, `npm run build:pages`, then `npx vite preview --config vite.pages.config.ts --host 127.0.0.1`. The `dist-pages` directory can be served from a static subdirectory. The browser edition makes no upload requests and works independently of Docker. Output image dimensions are limited to 64 megapixels and 16,384 pixels per side. WebP export requires browser encoder support.

For a fork, select **GitHub Actions** in **Settings → Pages → Build and deployment** and run the **Browser edition** workflow on `main`. It builds both workspaces, verifies the static edition in desktop and mobile Chromium viewports, and deploys the tested assets. Run the same release check locally with `npx playwright install chromium` and `node tests/browser_release.mjs` after building. Pass the deployed URL as the final argument to verify a live site.

The React/TypeScript workspace builds with `npm ci && npm run build`. For UI development, run the Compose services and then `npm run dev`. Vite proxies requests to the local API. FastAPI exposes interactive API documentation at [localhost:8765/docs](http://127.0.0.1:8765/docs).

The release tests run in the same ARM64 engine as the application. Run from the project directory with Docker Desktop available.

```sh
docker build --target engine -t multthaeverter-engine:local .
docker run --rm --network none -v "$PWD:/project:ro" -w /project -e PYTHONPATH=/project multthaeverter-engine:local python tests/release_matrix.py
docker run --rm --network none -v "$PWD:/project:ro" -w /project -e PYTHONPATH=/project multthaeverter-engine:local python tests/output_properties.py
docker run --rm --network none -v "$PWD:/project:ro" -w /project -e PYTHONPATH=/project multthaeverter-engine:local python tests/queue_check.py
```

For RAW coverage, mount a directory of real camera samples read-only and set `RAW_FIXTURES` to its container path. The queue test uses `fixture.cr3`. The matrix infers the remaining samples from their extensions and lists missing RAW families. For a live playlist test, use an internet-connected test container and supply both `TEST_PLAYLIST_URL` and `TEST_VIDEO_ID`. The queue test creates an independent temporary database and deletes it on exit.

## PDF workbench

The editing milestone and expanded tool catalog are available in **PDF Tools**. Select **Edit text and annotate**, **Fill and sign**, **Create form fields**, or **Permanently redact** to open the page editor. Other operations cover OCR, page layout, forms and passwords, table and slide export, batch production, and saved workflows. **Documents & E-books** supports basic web-page import. Dedicated article and paper text extraction and summarization are planned for a later release.

[PDF tool mapping and acceptance examples](PDF-tools.md) lists each reference tool and its MultThaeVerter equivalent. Redaction exports flattened pages with the selected pixels erased. Typed, drawn, and uploaded signatures are visual signatures. OCR uses the installed English language data.

```sh
docker run --rm --network none -v "$PWD:/project:ro" -w /project -e PYTHONPATH=/project multthaeverter-engine:local python tests/pdf_milestones.py
docker run --rm --network none -v "$PWD:/project:ro" -w /project -e PYTHONPATH=/project multthaeverter-engine:local python tests/source_reuse.py
```

## Project

See the [batch performance results](BENCHMARKS.md), [contribution guide](CONTRIBUTING.md), [AGPLv3 license](LICENSE) and [third-party notices](THIRD-PARTY.md).
