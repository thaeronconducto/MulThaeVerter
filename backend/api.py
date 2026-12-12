import asyncio
import json
import shutil
import tempfile
import time
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from urllib.parse import urlparse
from typing import Literal
from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, SecretStr
from starlette.background import BackgroundTask
from starlette.middleware.trustedhost import TrustedHostMiddleware
from . import catalog, store, pdf_catalog, raw_photo
from .inspectors import inspect_file, youtube_sources
from .engines import archive
from .events import QueueEvents
from .web_document import import_webpage


@asynccontextmanager
async def lifespan(app):
    store.init()
    app.state.events = QueueEvents()
    monitor = asyncio.create_task(app.state.events.serve())
    try:
        yield
    finally:
        monitor.cancel()
        with suppress(asyncio.CancelledError):
            await monitor


app = FastAPI(title="MultThaeVerter", lifespan=lifespan)
app.add_middleware(
    TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "[::1]"]
)


@app.middleware("http")
async def local_origin(request, call_next):
    origin = request.headers.get("origin")
    if (
        origin
        and urlparse(origin).hostname not in ("localhost", "127.0.0.1", "::1")
        and urlparse(origin).netloc != request.headers.get("host")
    ):
        return JSONResponse(
            {"detail": "Use the local workspace to access these files."},
            status_code=403,
        )
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@app.exception_handler(ValueError)
async def invalid(request, exc):
    return JSONResponse({"detail": str(exc)}, status_code=422)


class PhotoCrop(BaseModel):
    x: int = Field(ge=0)
    y: int = Field(ge=0)
    width: int = Field(gt=0)
    height: int = Field(gt=0)


class Spec(BaseModel):
    sources: list[str] = Field(min_length=1)
    target: str
    operation: str = "convert"
    bitrate: int = 192
    resolution: int = 1080
    quality: int = Field(80, ge=1, le=100)
    width: int | None = Field(None, ge=1, le=16384)
    height: int | None = Field(None, ge=1, le=16384)
    aspect: bool = True
    crop: PhotoCrop | None = None
    pages: str = ""
    angle: Literal[90, 180, 270] = 90
    params: dict = Field(default_factory=dict)
    password: SecretStr | None = None


class Batch(BaseModel):
    items: list[Spec] = Field(min_length=1)


class Link(BaseModel):
    url: str


@app.get("/api/catalog")
def capabilities():
    return {
        "families": catalog.FAMILIES,
        "raw_formats": catalog.RAW,
        "aliases": catalog.ALIASES,
        "tools": catalog.PDF_TOOLS,
        "pdf_workbench": pdf_catalog.TOOLS,
        "workflow_tools": pdf_catalog.CHAIN,
        "routes": {e: catalog.outputs(e) for g in catalog.FAMILIES.values() for e in g},
        "compressible": [
            e for g in catalog.FAMILIES.values() for e in g if catalog.compressible(e)
        ],
        "youtube_outputs": catalog.outputs("youtube"),
        "retention_hours": store.TTL / 3600,
    }


@app.post("/api/sources")
def upload(file: UploadFile = File(...)):
    name = Path((file.filename or "untitled").replace("\\", "/")).name
    ext = catalog.extension(name)
    family = catalog.family(ext)
    if not family:
        raise ValueError("Unsupported file format: " + (ext or name))
    meta = dict(
        id=store.uid(), name=name, ext=ext, family=family, outputs=catalog.outputs(ext)
    )
    path = store.source_path(meta)
    path.parent.mkdir()
    try:
        with path.open("wb") as out:
            shutil.copyfileobj(file.file, out, length=1024 * 1024)
        meta["size"] = path.stat().st_size
        if not meta["size"]:
            raise ValueError("This file is empty.")
        return store.save_source(inspect_file(meta))
    except Exception as exc:
        shutil.rmtree(path.parent, ignore_errors=True)
        raise ValueError(f"Unable to read {name}. {str(exc)[:240]}") from exc


@app.post("/api/webpage")
def webpage(link: Link):
    try:
        return import_webpage(link.url)
    except (OSError, ValueError) as exc:
        raise ValueError(str(exc)[:300]) from exc


@app.post("/api/youtube")
def youtube(link: Link):
    try:
        return youtube_sources(link.url)
    except Exception as exc:
        raise ValueError(str(exc)[:500]) from exc


@app.get("/api/sources/{key}/preview")
def preview(key: str):
    with store.db() as c:
        meta = store.get_source(c, key)
    if meta["ext"] != "pdf":
        raise HTTPException(404)
    return FileResponse(store.source_path(meta), media_type="application/pdf")


@app.get("/api/sources/{key}/photo-preview")
def photo_preview(key: str):
    with store.db() as c:
        meta = store.get_source(c, key)
    if meta.get("can_crop"):
        return raw_photo.image_preview(store.source_path(meta))
    if meta["ext"] not in catalog.RAW:
        raise HTTPException(404)
    return raw_photo.preview(store.source_path(meta))


@app.delete("/api/sources/{key}")
def remove_source(key: str):
    with store.db() as c:
        if not store.discard_sources(c, [key]):
            raise HTTPException(
                409, "This source belongs to a queued job or has expired."
            )
    shutil.rmtree(store.ROOT / "sources" / key, ignore_errors=True)
    return {"deleted": True}


@app.post("/api/jobs", status_code=201)
def enqueue(batch: Batch):
    ids = []
    with store.db() as c:
        c.execute("BEGIN IMMEDIATE")
        for item in batch.items:
            spec = item.model_dump(exclude={"password"})
            if "password" in spec["params"]:
                raise ValueError("Use the private password field.")
            if item.operation in ("protect", "unlock") and not item.password:
                raise ValueError("Enter the PDF password.")
            sources = [store.get_source(c, k) for k in item.sources]
            for src in sources:
                catalog.validate_settings(src, spec)
            if spec["operation"] in ("alternate", "merge") and len(sources) < 2:
                raise ValueError("Select at least two PDFs to merge.")
            if (
                spec["operation"] not in ("merge", *pdf_catalog.MULTI)
                and len(sources) != 1
            ):
                raise ValueError("Choose one source for each conversion.")
            if sources[0]["ext"] == "pdf":
                groups = catalog.page_groups(spec["pages"], sources[0]["pages"])
                if item.operation == "reorder" and sorted(
                    i for group in groups for i in group
                ) != list(range(sources[0]["pages"])):
                    raise ValueError(
                        "For reorder, include each page exactly once. Use extract to keep a subset."
                    )
                if item.operation in ("delete", "reorder") and not item.pages.strip():
                    raise ValueError("Enter the page numbers for this operation.")
            key, now = store.uid(), time.time()
            spec["queued_at"] = now
            spec["estimate"] = catalog.estimate(sources[0], spec)
            c.execute(
                "INSERT INTO jobs(id,spec,state,stage,created,updated) VALUES(?,?,'queued','Queued',?,?)",
                (key, json.dumps(spec), now, now),
            )
            c.executemany(
                "INSERT INTO inputs VALUES(?,?,?)",
                [(key, s, i) for i, s in enumerate(item.sources)],
            )
            if item.password and item.operation in ("protect", "unlock"):
                c.execute(
                    "INSERT INTO job_credentials VALUES(?,?)",
                    (key, item.password.get_secret_value()),
                )
            ids.append(key)
    return {"ids": ids}


def snapshot():
    with store.db() as c:
        beat = c.execute("SELECT value FROM health WHERE key='worker'").fetchone()
    return {"jobs": store.jobs(), "worker": bool(beat and time.time() - beat[0] < 15)}


@app.get("/api/jobs")
def list_jobs():
    return snapshot()


@app.get("/api/events")
async def events(request: Request):
    return StreamingResponse(
        request.app.state.events.stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.post("/api/jobs/{key}/cancel")
def cancel(key: str):
    with store.db() as c:
        cur = c.execute(
            """UPDATE jobs SET state=CASE state WHEN 'queued' THEN 'cancelled' ELSE 'cancelling' END,
          stage=CASE state WHEN 'queued' THEN 'Cancelled' ELSE 'Cancelling' END,updated=?
          WHERE id=? AND state IN ('queued','running')""",
            (time.time(), key),
        )
        if not cur.rowcount:
            raise HTTPException(409, "This job has already stopped.")
    return {"ok": True}


@app.post("/api/jobs/{key}/retry")
def retry(key: str):
    with store.db() as c:
        cur = c.execute(
            """UPDATE jobs SET state='queued',stage='Queued',progress=NULL,error=NULL,note=NULL,result=NULL,size=NULL,updated=?,spec=json_set(json_remove(spec,'$.estimate_range'),'$.queued_at',?)
          WHERE id=? AND state IN ('failed','cancelled','interrupted')""",
            (time.time(), time.time(), key),
        )
        if not cur.rowcount:
            raise HTTPException(409, "Only stopped jobs can be retried.")
    return {"ok": True}


@app.delete("/api/jobs/{key}")
def delete(key: str):
    with store.db() as c:
        c.execute("BEGIN IMMEDIATE")
        sources = [
            r[0] for r in c.execute("SELECT source FROM inputs WHERE job=?", (key,))
        ]
        cur = c.execute(
            "DELETE FROM jobs WHERE id=? AND state IN ('completed','failed','cancelled','interrupted','queued')",
            (key,),
        )
        if not cur.rowcount:
            raise HTTPException(409, "Stop the running conversion before deleting it.")
        removed = store.discard_sources(c, sources)
    shutil.rmtree(store.ROOT / "jobs" / key, ignore_errors=True)
    for sid in removed:
        shutil.rmtree(store.ROOT / "sources" / sid, ignore_errors=True)
    return {"deleted": True}


@app.get("/api/jobs/{key}/download")
def download(key: str):
    with store.db() as c:
        row = c.execute(
            "SELECT result FROM jobs WHERE id=? AND state='completed'", (key,)
        ).fetchone()
    if not row:
        raise HTTPException(404, "This output is unavailable.")
    path = store.ROOT / "jobs" / key / row[0]
    return FileResponse(path, filename=path.name)


@app.get("/api/downloads.zip")
def download_all():
    with store.db() as c:
        rows = list(
            c.execute(
                "SELECT id,result FROM jobs WHERE state='completed' ORDER BY created"
            )
        )
    if not rows:
        raise HTTPException(404, "Complete a conversion first.")
    temp = tempfile.TemporaryDirectory()
    try:
        dest = archive(
            [(store.ROOT / "jobs" / r[0] / r[1], r[1]) for r in rows],
            Path(temp.name) / "MultThaeVerter.zip",
        )
    except Exception:
        temp.cleanup()
        raise
    return FileResponse(
        dest, filename=dest.name, background=BackgroundTask(temp.cleanup)
    )


if Path("dist").is_dir():
    app.mount("/", StaticFiles(directory="dist", html=True), name="workspace")
