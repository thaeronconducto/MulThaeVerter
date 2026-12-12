"""End-to-end checks against a disposable API, SQLite database and worker."""

import io
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
import uuid
import zipfile

from backend.inspectors import command


def run(root):
    env = {**os.environ, "MULT_DATA": str(root / "data")}
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    base = "http://127.0.0.1:" + str(port) + "/api/"

    def request(path, data=None, method=None, headers=None, raw=False):
        if isinstance(data, dict):
            data = json.dumps(data).encode()
            headers = {"Content-Type": "application/json"}
        req = urllib.request.Request(
            base + path, data=data, method=method, headers=headers or {}
        )
        with urllib.request.urlopen(req, timeout=150) as res:
            return res.read() if raw else json.load(res)

    def upload(path, name=None):
        mark = uuid.uuid4().hex
        head = f'--{mark}\r\nContent-Disposition: form-data; name="file"; filename="{name or path.name}"\r\nContent-Type: application/octet-stream\r\n\r\n'.encode()
        return request(
            "sources",
            head + path.read_bytes() + f"\r\n--{mark}--\r\n".encode(),
            headers={"Content-Type": "multipart/form-data; boundary=" + mark},
        )

    def wait_for(fn, timeout=150):
        limit = time.monotonic() + timeout
        while time.monotonic() < limit:
            try:
                result = fn()
                if result:
                    return result
            except OSError:
                pass
            time.sleep(0.15)
        raise AssertionError("Timed out waiting for " + fn.__name__)

    def job(key):
        return next(r for r in request("jobs")["jobs"] if r["id"] == key)

    def settled(keys):
        rows = [job(key) for key in keys]
        return (
            rows
            if all(
                r["state"] in ("completed", "failed", "cancelled", "interrupted")
                for r in rows
            )
            else None
        )

    def start_worker():
        return subprocess.Popen(
            [sys.executable, "-m", "backend.worker"],
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

    server = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "backend.api:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--log-level",
            "error",
        ],
        env=env,
    )
    worker = start_worker()
    try:
        wait_for(lambda: request("jobs")["worker"])
        command(
            [
                "ffmpeg",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=440:duration=300",
                root / "audio.wav",
            ]
        )
        audio = upload(root / "audio.wav")
        command(
            [
                "convert",
                "-size",
                "40x30",
                "xc:green",
                "(",
                "+clone",
                "-fill",
                "blue",
                "-colorize",
                "100",
                ")",
                "(",
                "+clone",
                ")",
                root / "layers.psd",
            ]
        )
        picture = upload(root / "layers.psd")
        # Create two named worksheets with distinguishable values.
        mime = "application/vnd.oasis.opendocument.spreadsheet"
        ns = 'xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"'
        rows = "".join(
            f'<table:table table:name="{s}"><table:table-row><table:table-cell office:value-type="string"><text:p>{s}</text:p></table:table-cell></table:table-row></table:table>'
            for s in ("North", "South")
        )
        with zipfile.ZipFile(root / "sheets.ods", "w") as z:
            z.writestr("mimetype", mime)
            z.writestr(
                "content.xml",
                f'<office:document-content {ns} office:version="1.2"><office:body><office:spreadsheet>{rows}</office:spreadsheet></office:body></office:document-content>',
            )
            z.writestr(
                "META-INF/manifest.xml",
                f'<manifest:manifest xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0"><manifest:file-entry manifest:full-path="/" manifest:media-type="{mime}"/><manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml"/></manifest:manifest>',
            )
        workbook = upload(root / "sheets.ods")
        bad = upload(root / "layers.psd", "retry.psd")
        missing = root / "data" / "sources" / bad["id"] / "input.psd"
        missing.rename(root / "available-after-retry.psd")
        spec = lambda src, target, **options: dict(
            sources=[src["id"]], target=target, **options
        )
        items = [
            spec(audio, "mp3"),
            spec(picture, "png"),
            spec(picture, "png"),
            spec(workbook, "csv"),
            spec(bad, "png"),
        ]
        if os.getenv("RAW_FIXTURES"):
            items.append(
                spec(
                    upload(Path(os.environ["RAW_FIXTURES"]) / "fixture.cr3"),
                    "jpg",
                    width=120,
                )
            )
        playlist = os.getenv("TEST_PLAYLIST_URL")
        if playlist:
            choices = request("youtube", {"url": playlist})
            entry = next(
                x for x in choices if x["url"].endswith(os.environ["TEST_VIDEO_ID"])
            )
            print(
                f"Live playlist preview: {len(choices)} entries, selected {entry['name']}",
                flush=True,
            )
            items.append(spec(entry, "mp3", bitrate=128))
        keys = request("jobs", {"items": items})["ids"]
        observed = []

        def check():
            rows = request("jobs")["jobs"]
            observed.extend(
                (r["stage"], r["progress"]) for r in rows if r["state"] == "running"
            )
            return settled(keys)

        rows = wait_for(check, 240)
        for i, row in enumerate(rows):
            if i != 4:
                assert row["state"] == "completed", (i, row["stage"], row["error"])
        assert rows[4]["state"] == "failed"
        assert rows[0]["spec"]["estimate"] == 7200000
        assert abs(rows[0]["size"] - 7200000) < 72000
        print(
            "Five-minute MP3: estimated 7,200,000 bytes; actual",
            rows[0]["size"],
            flush=True,
        )
        assert any(s == "Encoding" and p is not None for s, p in observed), observed
        (root / "available-after-retry.psd").rename(missing)
        request("jobs/" + keys[4] + "/retry", method="POST")
        assert wait_for(lambda: settled([keys[4]]))[0]["state"] == "completed"
        with zipfile.ZipFile(
            io.BytesIO(request("jobs/" + keys[3] + "/download", raw=True))
        ) as z:
            assert sorted(z.read(n).decode().strip() for n in z.namelist()) == [
                "North",
                "South",
            ]
        with zipfile.ZipFile(io.BytesIO(request("downloads.zip", raw=True))) as z:
            assert len(z.namelist()) == len(items) == len(set(z.namelist()))
        # Hold a job in its claimed state until the actual supervisor is restarted.
        key = request("jobs", {"items": [spec(audio, "m4a")]})["ids"][0]
        wait_for(lambda: job(key)["state"] == "running")
        worker.terminate()
        worker.wait(timeout=20)
        worker = start_worker()
        wait_for(lambda: job(key)["state"] == "interrupted")
        request("jobs/" + key + "/retry", method="POST")
        assert wait_for(lambda: settled([key]))[0]["state"] == "completed"
        key2 = request("jobs", {"items": [spec(audio, "m4a")]})["ids"][0]
        wait_for(lambda: job(key2)["state"] == "running")
        request("jobs/" + key2 + "/cancel", method="POST")
        assert wait_for(lambda: settled([key2]))[0]["state"] == "cancelled"
        for k in [*keys, key, key2]:
            request("jobs/" + k, method="DELETE")
        assert not request("jobs")["jobs"]
        assert not list((root / "data" / "jobs").iterdir())
        print(
            "Mixed batch, measured progress, ZIP names, individual download, retry, restart, cancellation and deletion passed.",
            flush=True,
        )
    finally:
        worker.terminate()
        worker.wait(timeout=20)
        server.terminate()
        server.wait(timeout=20)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        run(Path(temp))
