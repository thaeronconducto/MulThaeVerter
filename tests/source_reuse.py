"""A simultaneous batch shares one retrieval, including its upstream failure."""

import shutil
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import yt_dlp
from backend import catalog, store, youtube
from backend.api import Batch, Spec, enqueue
from backend.inspectors import command


def run(root):
    store.ROOT = root / "workspace"
    store.init()
    media = root / "video.mp4"
    command(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=s=64x48:d=0.3",
            "-f",
            "lavfi",
            "-i",
            "sine=duration=0.3",
            "-shortest",
            media,
        ]
    )
    for denied in (False, True):
        meta = store.save_source(
            dict(
                id=store.uid(),
                ext="youtube",
                name="Fixture",
                family="YouTube",
                outputs=catalog.outputs("youtube"),
            )
        )
        enqueue(
            Batch(
                items=[
                    Spec(sources=[meta["id"]], target=t, resolution=360)
                    for t in (*catalog.AUDIO, *catalog.VIDEO)
                ]
            )
        )
        rows = [r for r in store.jobs() if r["sources"][0]["id"] == meta["id"]]

        def retrieve(meta, capacity, folder, report):
            assert capacity == 360
            time.sleep(0.05)
            if denied:
                raise yt_dlp.utils.DownloadError("Sign in to confirm this request")
            return Path(shutil.copyfile(media, folder / "download.mp4"))

        def read(row):
            folder = root / row["id"]
            folder.mkdir()
            try:
                return youtube.source_media(meta, row["spec"], folder, lambda *_: None)
            except ValueError as exc:
                return str(exc)

        with patch.object(youtube, "download", side_effect=retrieve) as mocked:
            with ThreadPoolExecutor(max_workers=3) as pool:
                results = list(pool.map(read, rows))
            assert len(set(results)) == 1 and mocked.call_count == 1
            if denied:
                assert "requires sign-in" in results[0]
            else:
                assert results[0].read_bytes() == media.read_bytes()
    print(
        "Six simultaneous formats shared one retrieval. Upstream denial was propagated once.",
        flush=True,
    )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        run(Path(temp))
