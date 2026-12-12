"""Verify the optimized paths. Optional private RAW fixtures stay on the host."""
import fcntl
import json
import os
import shutil
import tempfile
import zipfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageChops
from backend import engines, raw_photo, store
from backend.api import delete


def source():
    meta = store.save_source(dict(id=store.uid(), ext="cr3", name="photo.cr3"))
    path = store.source_path(meta)
    path.parent.mkdir()
    path.touch()
    return meta, path


def queue_and_zip(root):
    first, _ = source()
    second, _ = source()
    with store.db() as db:
        for i in range(200):
            key = str(i)
            db.execute("INSERT INTO jobs(id,spec,state,stage,created,updated) VALUES(?,?,'queued','Queued',0,0)", (key, '{}'))
            db.executemany("INSERT INTO inputs VALUES(?,?,?)",
                           [(key, second['id'], 0), (key, first['id'], 1)])
    selects = []
    connect = store.db

    @contextmanager
    def trace():
        with connect() as db:
            db.set_trace_callback(lambda sql: selects.append(sql) if sql.startswith("SELECT ") else None)
            yield db

    with patch.object(store, "db", trace):
        rows = store.jobs()
    assert len(rows) == 200 and len(selects) == 2
    assert all(r["sources"] == [second, first] for r in rows)
    assert store.queue_stamp()[0] == 200
    png, text = root / "canvas.png", root / "notes.txt"
    Image.new("RGB", (32, 32), "red").save(png)
    text.write_text("Line.\n" * 200)
    with zipfile.ZipFile(engines.archive([(png, png.name), (png, png.name), (text, text.name)], root / "out.zip")) as z:
        assert [i.compress_type for i in z.infolist()] == [zipfile.ZIP_STORED, zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED]
        assert z.read("canvas (2).png") == png.read_bytes() and z.testzip() is None
    print("200 jobs, two ordered bulk reads and distinct ZIP entries with correct compression.")


def cache_limits():
    def fake(src, dest):
        Image.new("RGB", (512, 512), "blue").save(dest)

    def consume(path):
        with raw_photo.developed_frame(path) as frame:
            return raw_photo.read_pixels(frame).size

    meta, p = source()
    _, q = source()
    with patch.dict(os.environ, MULT_RAW_CACHE_MIB="1"), patch.object(raw_photo, "develop", side_effect=fake) as develop:
        with ThreadPoolExecutor(2) as pool:
            assert list(pool.map(consume, [p, p])) == [(512, 512)] * 2
        assert develop.call_count == 1
        with raw_photo.developed_frame(p) as leased:
            consume(q)
            assert not list(p.parent.glob("*.tiff"))
            assert raw_photo.read_pixels(leased).size == (512, 512)
        consume(p)
        assert develop.call_count == 3
        with store.db() as db:
            db.execute("INSERT INTO jobs(id,spec,state,stage,created,updated) VALUES('cache','{}','completed','Completed',0,0)")
            db.execute("INSERT INTO inputs VALUES('cache',?,0)", (meta["id"],))
        delete("cache")
        assert not p.parent.exists()
        stage = q.parent / "raw-srgb-v1.partial.tiff"
        stage.touch()
        with (q.parent / "raw-develop.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            store.cleanup()
            assert stage.exists()
        store.cleanup()
        assert not stage.exists()
        consume(q)
        with store.db() as db:
            db.execute("UPDATE sources SET created=0 WHERE id=?", (q.parent.name,))
        store.cleanup()
        assert not q.parent.exists()
        _, r = source()
        with patch.dict(os.environ, MULT_RAW_CACHE_MIB="0"):
            consume(r)
            consume(r)
            assert not list(r.parent.glob("*.tiff"))
    print("Concurrent RAW reads, cache eviction, active leases, cancellation cleanup, delete, expiry and disabled cache passed.")


def real_raw(root):
    _, path = source()
    shutil.copyfile(os.environ["RAW_TEST_FILE"], path)
    spec = {"width": None, "height": None, "aspect": True}
    with patch.object(raw_photo, "develop", wraps=raw_photo.develop) as develop:
        preview = raw_photo.preview(path)
        full = engines.image(path, root / "full.png", spec)
        with Image.open(os.environ["EXPECTED_RAW_PNG"]) as expected, Image.open(full) as actual:
            assert expected.size == actual.size == (preview["width"], preview["height"])
            assert ImageChops.difference(expected.convert("RGB"), actual.convert("RGB")).getbbox() is None
            crop = json.loads(os.environ.get("RAW_CROP", '{"x":10,"y":10,"width":128,"height":128}'))
            out = engines.image(path, root / "crop.png", {**spec, "crop": crop})
            box = (crop["x"], crop["y"], crop["x"] + crop["width"], crop["y"] + crop["height"])
            with Image.open(out) as cropped:
                assert ImageChops.difference(cropped.convert("RGB"), expected.convert("RGB").crop(box)).getbbox() is None
                assert cropped.info["icc_profile"]
        assert develop.call_count == 1
    print(f"Real RAW preview, {actual.width}×{actual.height} PNG and {crop['width']}×{crop['height']} crop: one development, every RGB pixel matched.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        store.ROOT = root / "workspace"
        store.init()
        queue_and_zip(root)
        cache_limits()
        if os.getenv("RAW_TEST_FILE"):
            real_raw(root)
