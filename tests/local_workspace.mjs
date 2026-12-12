// Run against an isolated, empty local API with the built frontend and worker.
import assert from "node:assert/strict";
import { chromium } from "playwright";

const base = new URL(process.argv[2]);
if (base.hostname !== "127.0.0.1" || base.port === "8765")
  throw Error("Use a disposable loopback converter on a separate port.");
const browser = await chromium.launch({ channel: process.env.BROWSER_CHANNEL || undefined });
try {
  const context = await browser.newContext();
  const tab = await context.newPage();
  const observer = await context.newPage();
  await Promise.all([tab.goto(base.href), observer.goto(base.href)]);
  const open = (page, name) => page.getByRole("button", { name, exact: true }).click();
  await observer.getByRole("button", { name: "Engine online" }).waitFor();
  await open(observer, "Conversion queue");
  assert.equal(await tab.getByText(/^(quick tools|library)$/i).count(), 0);
  for (const name of ["Conversion queue", "Format guide"]) {
    const button = tab.getByRole("button", { name, exact: true });
    assert.equal((await button.innerText()).trim(), "");
  }
  await open(tab, "Format guide");
  await tab.getByRole("dialog").waitFor();
  await open(tab, "Close");
  await open(tab, "YouTube links");
  await tab.getByPlaceholder(/Paste YouTube links/).waitFor();
  for (const name of ["Audio & Video", "Images", "Documents & E-books", "PDF Tools", "Compression"]) {
    await open(tab, name);
    await tab.getByRole("button", { name: "Choose files" }).waitFor();
    assert.equal(await tab.getByRole("button", { name: "YouTube links" }).count(), 0);
  }
  await open(tab, "YouTube");
  await tab.getByPlaceholder(/Paste YouTube links/).waitFor();
  await open(tab, "Documents & E-books");
  await tab.locator('input[type="file"]').first().setInputFiles({
    name: "synthetic-release-note.txt", mimeType: "text/plain",
    buffer: Buffer.from("Converter release fixture.\n"),
  });
  await tab.getByRole("checkbox", { name: "Select synthetic-release-note.txt" }).waitFor();
  await tab.getByLabel("Output format").selectOption("pdf");
  await open(tab, "Start conversion");
  const download = observer.getByRole("link", { name: "Download synthetic-release-note.txt" });
  await download.waitFor();
  await observer.reload();
  await download.waitFor();
  const location = await download.getAttribute("href");
  const bytes = await (await context.request.get(new URL(location, base).href)).body();
  assert.equal(bytes.subarray(0, 5).toString(), "%PDF-");
  const cdp = await browser.newBrowserCDPSession();
  const { targetInfos } = await cdp.send("Target.getTargets");
  assert.equal(targetInfos.filter((t) => t.type === "shared_worker" && t.url.startsWith(base.origin)).length, 1);
  await open(observer, "Delete now");
  await tab.getByText("Your queue is empty", { exact: true }).waitFor();
  console.log("Workspace labels, source restrictions, icon buttons, cross-tab live queue, refresh recovery and PDF download verified.");
} finally {
  await browser.close();
}
