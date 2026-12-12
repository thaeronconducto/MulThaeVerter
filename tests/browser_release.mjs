// Run against a built Pages directory or pass a live project URL as the first argument.
import assert from "node:assert/strict";
import { createServer } from "node:http";
import { readFile, stat } from "node:fs/promises";
import path from "node:path";
import { chromium } from "playwright";
import { PDFDocument } from "pdf-lib";
import { unzipSync } from "fflate";

const prefix = "/MulThaeVerter/";
let server;
let base = process.argv[2];
if (!base) {
  const root = path.resolve("dist-pages");
  server = createServer(async (req, res) => {
    try {
      const pathname = new URL(req.url, "http://localhost").pathname;
      if (!pathname.startsWith(prefix)) throw Error();
      const file = path.resolve(
        root,
        pathname.slice(prefix.length) || "index.html",
      );
      if (!file.startsWith(root + path.sep) || !(await stat(file)).isFile())
        throw Error();
      const types = {
        ".html": "text/html",
        ".js": "text/javascript",
        ".mjs": "text/javascript",
        ".css": "text/css",
        ".svg": "image/svg+xml",
      };
      res.writeHead(200, {
        "Content-Type": types[path.extname(file)] || "application/octet-stream",
      });
      res.end(await readFile(file));
    } catch {
      res.writeHead(404).end();
    }
  });
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  base = "http://127.0.0.1:" + server.address().port + prefix;
}
let browser;
try {
  browser = await chromium.launch({
    channel: process.env.BROWSER_CHANNEL || undefined,
    headless: true,
  });
  for (const mobile of [false, true]) {
    const context = await browser.newContext({
      viewport: mobile
        ? { width: 390, height: 844 }
        : { width: 1360, height: 940 },
      isMobile: mobile,
      hasTouch: mobile,
      acceptDownloads: true,
    });
    const page = await context.newPage(),
      failures = [],
      requests = [];
    context.on("request", (r) => {
      if (/^https?:/.test(r.url()))
        requests.push({
          url: r.url(),
          method: r.method(),
          body: r.postDataBuffer(),
        });
    });
    page.on("pageerror", (e) => failures.push(e.message));
    await page.goto(base);
    async function nav(name) {
      if (mobile)
        await page.getByRole("button", { name: "Open navigation" }).click();
      await page.getByRole("button", { name, exact: true }).click();
    }
    async function download(name) {
      const waiting = page.waitForEvent("download");
      await page
        .getByRole("link", { name: "Download " + name, exact: true })
        .click();
      const item = await waiting,
        chunks = [];
      for await (const bytes of await item.createReadStream())
        chunks.push(bytes);
      return Buffer.concat(chunks);
    }
    async function run() {
      await page
        .getByRole("button", { name: "Start conversion", exact: true })
        .click();
    }
    const png = await page.evaluate(() => {
      const c = document.createElement("canvas");
      c.width = 30;
      c.height = 20;
      const ctx = c.getContext("2d");
      ctx.fillStyle = "red";
      ctx.fillRect(10, 0, 20, 20);
      return c.toDataURL().split(",")[1];
    });
    await page
      .getByLabel("Choose source files")
      .setInputFiles({
        name: "synthetic-private-fixture.png",
        mimeType: "image/png",
        buffer: Buffer.from(png, "base64"),
      });
    await page
      .getByRole("button", { name: "Crop synthetic-private-fixture.png" })
      .click();
    await page.getByLabel("Left (px)").fill("10");
    await page.getByLabel("Crop width (px)").fill("20");
    await page.getByRole("button", { name: "Apply crop" }).click();
    await page.getByLabel("Max width (px)").fill("10");
    for (const f of ["png", "jpeg", "webp"]) {
      await page.getByLabel("Output format").selectOption(f);
      await run();
      const result = await download(
        "synthetic-private-fixture-converted." + (f === "jpeg" ? "jpg" : f),
      );
      const [width, height, r, g, b] = await page.evaluate(
        async ({ bytes, type }) => {
          const data = Uint8Array.from(atob(bytes), (c) => c.charCodeAt(0));
          const image = await createImageBitmap(new Blob([data], { type }));
          const canvas = document.createElement("canvas");
          canvas.width = image.width;
          canvas.height = image.height;
          const ctx = canvas.getContext("2d");
          ctx.drawImage(image, 0, 0);
          return [
            image.width,
            image.height,
            ...ctx.getImageData(5, 5, 1, 1).data,
          ];
        },
        { bytes: result.toString("base64"), type: "image/" + f },
      );
      assert.equal(width, 10);
      assert.equal(height, 10);
      assert(r > 230 && g < 20 && b < 20);
    }
    await nav("PDF Tools");
    const docs = [];
    for (const [i, widths] of [
      [1, [210, 230]],
      [2, [310]],
    ]) {
      const doc = await PDFDocument.create();
      for (const width of widths)
        doc.addPage([width, 400]).drawText("Synthetic fixture");
      docs.push({
        name: "private-test-" + i + ".pdf",
        mimeType: "application/pdf",
        buffer: Buffer.from(await doc.save()),
      });
    }
    await page.getByLabel("Choose source files").setInputFiles(docs);
    await page
      .getByRole("button", { name: "Preview private-test-1.pdf" })
      .click();
    await page.getByText("Page 1 of 2", { exact: true }).waitFor();
    await page.waitForFunction(() => {
      const c = document.querySelector("dialog canvas");
      return c?.height > 350;
    });
    await page.getByRole("button", { name: "Next page" }).click();
    await page.getByText("Page 2 of 2", { exact: true }).waitFor();
    await page.getByRole("button", { name: "Close", exact: true }).click();
    await run();
    const merged = await PDFDocument.load(
      await download("private-test-1-merged.pdf"),
    );
    assert.deepEqual(
      merged.getPages().map((p) => p.getWidth()),
      [210, 230, 310],
    );
    await page
      .getByRole("button", { name: "Remove private-test-2.pdf" })
      .click();
    await page.getByLabel("PDF operation").selectOption("reorder");
    await page.getByLabel("Page order").fill("2,1");
    await run();
    const ordered = await PDFDocument.load(
      await download("private-test-1-reordered.pdf"),
    );
    assert.deepEqual(
      ordered.getPages().map((p) => p.getWidth()),
      [230, 210],
    );
    await page.getByLabel("PDF operation").selectOption("rotate");
    await page.getByLabel("Page range").fill("2");
    await run();
    const rotated = await PDFDocument.load(
      await download("private-test-1-rotated.pdf"),
    );
    assert.deepEqual(
      rotated.getPages().map((p) => p.getRotation().angle),
      [0, 90],
    );
    await page.getByLabel("PDF operation").selectOption("split");
    await run();
    const parts = Object.values(
      unzipSync(await download("private-test-1-split.zip")),
    );
    assert.deepEqual(
      await Promise.all(
        parts.map(async (p) => (await PDFDocument.load(p)).getPageCount()),
      ),
      [1, 1],
    );
    assert.equal(
      await page.evaluate(
        () => document.documentElement.scrollWidth > innerWidth,
      ),
      false,
    );
    for (const req of requests) {
      const u = new URL(req.url);
      assert.equal(u.origin, new URL(base).origin);
      assert(u.pathname.startsWith(new URL(base).pathname));
      assert(
        !u.pathname.includes("/api/") &&
          !u.search &&
          !u.pathname.includes("private-"),
      );
      assert.equal(req.method, "GET");
      assert.equal(req.body, null);
    }
    assert.deepEqual(failures, []);
    console.log(
      (mobile ? "Mobile" : "Desktop") +
        ": image dimensions and pixels, all PDF tools, preview, downloads and static-only requests verified.",
    );
    await context.close();
  }
} finally {
  await browser?.close();
  server?.close();
}
