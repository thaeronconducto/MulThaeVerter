"""Run in an isolated Linux release container. Uses synthetic files and the real API/worker."""
import argparse
import http.client
import json
import os
from pathlib import Path
import shutil
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request

HOST = "127.0.0.1:8876"


def call(route, body=None, headers=None):
    with urllib.request.urlopen(urllib.request.Request(
        f"http://{HOST}/api/{route}", data=body, headers=headers or {}
    ), timeout=90) as response:
        return json.load(response)


def fixtures(folder):
    from PIL import Image
    from docx import Document
    import pymupdf
    image = Image.linear_gradient("L").resize((1920, 1280)).convert("RGB")
    image.save(folder / "photo.png")
    with pymupdf.open() as pdf:
        for i in range(4):
            pdf.new_page().insert_text((30, 65), f"Test page {i + 1}")
        pdf.save(folder / "pages.pdf")
    doc = Document()
    doc.add_paragraph("Synthetic batch benchmark document.")
    doc.save(folder / "letter.docx")
    for name, pattern, codec in [("tone.wav", "sine=frequency=440:duration=5", "pcm_s16le"),
                                 ("clip.mp4", "testsrc2=size=640x360:rate=24:duration=3", "libx264")]:
        subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", pattern,
                        "-c", codec, str(folder / name)], check=True)


def upload(path, number):
    boundary = "benchmult42"
    name = f"fixture-{number:03d}{path.suffix}"
    body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{name}\"\r\n"
            f"Content-Type: application/octet-stream\r\n\r\n").encode() + path.read_bytes() + f"\r\n--{boundary}--\r\n".encode()
    return call("sources", body, {"Content-Type": "multipart/form-data; boundary="+boundary})["id"]


def memory_mib():
    # Container-wide resident anonymous memory; excludes the kernel filesystem cache.
    values = dict(line.split() for line in Path("/sys/fs/cgroup/memory.stat").read_text().splitlines())
    return (int(values["anon"]) + int(values.get("shmem", 0))) / 2**20


def disk_mib(root):
    total = 0
    for p in root.rglob("*"):
        try:
            total += p.stat().st_blocks * 512
        except FileNotFoundError:
            pass
    return total / 2**20


def listen():
    try:
        with urllib.request.urlopen(f"http://{HOST}/api/events", timeout=30) as r:
            for _ in r:
                pass
    except (OSError, http.client.IncompleteRead):
        pass


def trial(root, fixture_dir, workload):
    data = root / "data"
    temp = root / "tmp"
    temp.mkdir()
    env = {**os.environ, "MULT_DATA": str(data), "TMPDIR": str(temp)}
    processes = []
    photo = ("photo.png", "jpg", "convert")
    pdf = ("pages.pdf", "pdf", "rotate")
    sound = ("tone.wav", "mp3", "convert")
    video = ("clip.mp4", "mp4", "convert")
    office = ("letter.docx", "pdf", "convert")
    groups = {"mixed": [photo, pdf, sound, photo, pdf, video, photo, pdf, sound, office]*10,
              "photo": [photo]*16, "media": [video, sound]*6}
    try:
        for args in [["uvicorn", "backend.api:app", "--host", "127.0.0.1", "--port", "8876", "--log-level", "error"],
                     [sys.executable, "-m", "backend.worker"]]:
            processes.append(subprocess.Popen(args, env=env, stdout=subprocess.DEVNULL))
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            try:
                if call("jobs")["worker"]:
                    break
            except OSError:
                pass
            time.sleep(.1)
        else:
            raise RuntimeError("Engine did not start")
        threading.Thread(target=listen, daemon=True).start()
        items = [dict(sources=[upload(fixture_dir/name, i)], target=target, operation=op)
                 for i, (name, target, op) in enumerate(groups[workload])]
        start = time.time()
        call("jobs", json.dumps({"items":items}).encode(), {"Content-Type":"application/json"})
        peak_mem = peak_disk = 0
        with sqlite3.connect(data/"queue.sqlite3") as db:
            while time.time()-start < 1200:
                done, first, last = db.execute("SELECT count(*),min(updated),max(updated) FROM jobs WHERE state='completed'").fetchone()
                error = db.execute("SELECT error FROM jobs WHERE state='failed' LIMIT 1").fetchone()
                if error:
                    raise RuntimeError(error[0])
                peak_mem = max(peak_mem, memory_mib())
                peak_disk = max(peak_disk, disk_mib(root))
                if done == len(items):
                    return dict(seconds=round(last-start,2),first_s=round(first-start,2),
                                memory_mib=round(peak_mem,1), disk_mib=round(peak_disk,1))
                time.sleep(.15)
        raise RuntimeError("Batch timed out")
    finally:
        for process in reversed(processes):
            process.terminate()
            try:
                process.wait(6)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


if __name__ == "__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--workloads", nargs="+", choices=["mixed","photo","media"], default=["mixed","photo","media"])
    parser.add_argument("--runs", type=int, default=3)
    args=parser.parse_args()
    with tempfile.TemporaryDirectory() as scratch:
        fixtures_dir = Path(scratch)
        fixtures(fixtures_dir)
        for group in args.workloads:
            rows=[]
            for n in range(args.runs):
                with tempfile.TemporaryDirectory() as root:
                    rows.append(trial(Path(root), fixtures_dir, group))
                    print(json.dumps(dict(workload=group, run=n+1, **rows[-1])),flush=True)
            print(json.dumps(dict(workload=group, median={k:statistics.median(r[k] for r in rows) for k in rows[0]})),flush=True)
